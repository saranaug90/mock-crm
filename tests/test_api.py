"""HTTP-level tests for the mock CRM API."""

import logging
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from mock_crm.api import app
from mock_crm.crm_tokens import issue_token
from mock_crm.data import TICKETS
from mock_crm.models import Ticket

client = TestClient(app, headers={"X-API-Key": "test-key"})

reader = TestClient(app, headers={"X-API-Key": "read-key"})

TOKEN_SECRET = "test-token-secret-0123456789-abcdef"


@pytest.fixture(autouse=True)
def reset_tickets() -> Iterator[None]:
    """Restore the ticket list after each test, so tests can't affect each other."""
    original = list(TICKETS)
    yield
    TICKETS[:] = original


@pytest.fixture(autouse=True)
def api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give the CRM a known write key and read key for every test."""
    monkeypatch.setenv("CRM_WRITE_KEY", "test-key")
    monkeypatch.setenv("CRM_READ_KEY", "read-key")
    monkeypatch.setenv("CRM_TOKEN_SECRET", TOKEN_SECRET)


def bearer(scope: str, secret: str = TOKEN_SECRET, minutes: int = 5) -> dict[str, str]:
    """An Authorization header with a freshly issued token."""
    return {"Authorization": f"Bearer {issue_token('tester', scope, secret, minutes)}"}


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_read_missing_ticket_returns_404() -> None:
    response = client.get("/tickets/T-99")
    assert response.status_code == 404
    assert response.json()["detail"] == "Ticket T-99 not found"


def test_search_with_invalid_status_returns_422() -> None:
    response = client.get("/tickets", params={"status": "urgent"})
    assert response.status_code == 422


def test_open_ticket_returns_201_with_server_assigned_id() -> None:
    response = client.post("/tickets", json={"customer": "C-2", "priority": 4})
    assert response.status_code == 201
    body = response.json()
    assert body["id"] == "T-5"
    assert body["status"] == "open"


def test_patch_changes_status() -> None:
    response = client.patch("/tickets/T-1", json={"status": "pending"})
    assert response.status_code == 200
    assert response.json()["status"] == "pending"


def test_read_ticket_returns_200() -> None:
    response = client.get("/tickets/T-3")
    assert response.status_code == 200
    ticket = Ticket.model_validate(response.json())
    assert ticket.id == "T-3"
    assert ticket.priority == 5


def test_search_tickets_with_status_and_priority() -> None:
    response = client.get("/tickets", params={"status": "open", "min_priority": 4})
    assert response.status_code == 200
    assert response.json()[0] == "T-3"


def test_open_ticket_with_non_existant_customer_returns_404() -> None:
    response = client.post("/tickets", json={"customer": "C-99", "priority": "1"})
    assert response.status_code == 404


def test_open_ticket_with_extra_parameter_returns_422() -> None:
    response = client.post(
        "/tickets", json={"customer": "C-99", "priority": "1", "id": "1"}
    )
    assert response.status_code == 422


def test_change_ticket_with_business_rule_break_returns_422_and_ticket_unchanged() -> (
    None
):
    response = client.patch("/tickets/T-1", json={"status": "closed"})
    assert response.status_code == 422
    response = client.get("/tickets/T-1")
    assert response.json()["status"] == "open"


def test_change_ticket_returns_200_and_ticket_changed() -> None:
    response = client.patch(
        "/tickets/T-1", json={"status": "closed", "assignee": "Agent-3"}
    )
    assert response.status_code == 200
    response = client.get("/tickets/T-1")
    assert response.json()["status"] == "closed"


def test_change_ticket_with_non_existant_ticket_returns_404() -> None:
    response = client.patch("/tickets/T-99", json={"status": "pending"})
    assert response.status_code == 404


def test_read_customer_summary_with_non_existant_customer_returns_404() -> None:
    response = client.get("/customers/C-99/summary")
    assert response.status_code == 404


def test_read_customer_orders_with_no_orders_returns_empty_list() -> None:
    response = client.get("/customers/C-3/orders")
    assert response.status_code == 200
    assert response.json() == []


def test_open_ticket_for_unknown_customer_returns_404() -> None:
    response = client.post("/tickets", json={"customer": "C-99", "priority": "1"})
    assert response.status_code == 404


def test_request_witout_key_is_rejected() -> None:
    response = TestClient(app).get("/tickets/T-1")  # a client with no key
    assert response.status_code == 401


def test_request_with_wrong_key_is_rejected() -> None:
    response = TestClient(app, headers={"X-API-KEY": "wrong"}).get("/tickets/T-1")
    assert response.status_code == 401


def test_crm_without_configured_key_refuses_everyone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CRM_WRITE_KEY")
    monkeypatch.delenv("CRM_READ_KEY")
    response = client.get("/tickets/T-1")  # even with a key
    assert response.status_code == 503


def test_read_key_can_read() -> None:
    response = reader.get("/tickets/T-1")
    assert response.status_code == 200


def test_read_key_cannot_change_a_ticket() -> None:
    response = reader.patch("/tickets/T-1", json={"assignee": "Ravi"})
    assert response.status_code == 403
    assert client.get("/tickets/T-1").json()["assignee"] is None  # nothing changed


def test_read_token_can_read():
    response = TestClient(app).get("/tickets/T-1", headers=bearer("tickets:read"))
    assert response.status_code == 200


def test_read_token_cannot_patch():
    response = TestClient(app).patch(
        "/tickets/T-1", json={"assignee": "Ravi"}, headers=bearer("tickets:read")
    )
    assert response.status_code == 403


def test_forged_token_is_rejected():
    forged = bearer("tickets:write", secret="attacker-guess-0123456789-abcdefghij")
    response = TestClient(app).get("/tickets/T-1", headers=forged)
    assert response.status_code == 401


def test_expired_token_is_rejected():
    response = TestClient(app).get(
        "/tickets/T-1", headers=bearer("tickets:read", minutes=-1)
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Token has expired"


def test_change_is_logged_with_the_user(caplog):
    caplog.set_level(logging.INFO)
    response = TestClient(app).patch(
        "/tickets/T-1", json={"assignee": "Ravi"}, headers=bearer("tickets:write")
    )
    assert response.status_code == 200
    assert "Ticket T-1 updated by tester" in caplog.text
