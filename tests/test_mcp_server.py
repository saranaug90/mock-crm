"""Tests for the MCP server, using the in-process client and a fake CRM."""

import asyncio
import json
from typing import Any

import httpx
import pytest
from mcp import Client

from mock_crm import mcp_server

TICKET = {
    "id": "T-1",
    "customer": "C-1",
    "status": "open",
    "priority": 3,
    "assignee": None,
}
CUSTOMER = {
    "id": "C-1",
    "name": "Acme Corp",
    "email": "ops@acme.example",
    "tier": "gold",
}


class FakeCRM:
    """Answers like the CRM API, and records every request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if request.method == "PATCH" and path == "/tickets/T-1":
            changes = json.loads(request.content)  # the body the server sent, as a dict
            return httpx.Response(200, json={**TICKET, **changes})
        if path == "/tickets/T-500":
            raise httpx.ConnectError(
                "connection refused", request=request
            )  # pretend the CRM is down
        if path == "/tickets/T-1":
            return httpx.Response(200, json=TICKET)
        if path == "/customers/C-1":
            return httpx.Response(200, json=CUSTOMER)
        if path == "/tickets/T-99":
            return httpx.Response(404, json={"detail": "Ticket T-99 not found"})
        return httpx.Response(404, json={"detail": "Not found"})

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url="http://crm", transport=httpx.MockTransport(self.handle)
        )


@pytest.fixture
def fake_crm(monkeypatch: pytest.MonkeyPatch) -> FakeCRM:
    """Point the MCP server at a fake CRM for this test."""
    crm = FakeCRM()
    monkeypatch.setattr(mcp_server, "crm_client", crm.client)
    return crm


READ_ONLY_SERVER = mcp_server.build_server(allow_writes=False)
WRITE_SERVER = mcp_server.build_server(allow_writes=True)


async def list_tools(server=mcp_server.server) -> Any:
    async with Client(server) as client:
        return await client.list_tools()


async def call(name: str, args: dict[str, Any], server=mcp_server.server) -> Any:
    async with Client(server) as client:
        return await client.call_tool(name, args)


def test_lists_read_only_tools(fake_crm: FakeCRM) -> None:
    tools = {t.name: t for t in asyncio.run(list_tools(READ_ONLY_SERVER)).tools}
    assert set(tools) == {"get_ticket", "search_tickets", "get_customer"}
    assert tools["get_ticket"].annotations.read_only_hint is True


def test_get_ticket_returns_the_ticket(fake_crm: FakeCRM) -> None:
    result = asyncio.run(call("get_ticket", {"ticket_id": "T-1"}))
    assert result.is_error is False
    assert result.structured_content["id"] == "T-1"
    assert [r.method for r in fake_crm.requests] == ["GET"]


def test_get_ticket_returns_not_found(fake_crm: FakeCRM) -> None:
    result = asyncio.run(call("get_ticket", {"ticket_id": "T-99"}))
    assert result.is_error is True
    assert "Ticket T-99 not found" in result.content[0].text


def test_get_ticket_with_invalid_ticketid(fake_crm: FakeCRM) -> None:
    result = asyncio.run(call("get_ticket", {"ticket_id": "C-1"}))
    assert result.is_error is True
    assert (
        "pattern" in result.content[0].text
    )  # Pydantic: "String should match pattern '^T-\d+$'"
    assert fake_crm.requests == []  # rejected before any HTTP call


def test_get_customer_returns_the_customer(fake_crm: FakeCRM) -> None:
    result = asyncio.run(call("get_customer", {"customer_id": "C-1"}))
    assert result.is_error is False
    assert result.structured_content["id"] == "C-1"
    assert [r.url.path for r in fake_crm.requests] == ["/customers/C-1"]


def test_crm_unreachable_gives_a_clear_error(fake_crm: FakeCRM) -> None:
    result = asyncio.run(call("get_ticket", {"ticket_id": "T-500"}))
    assert result.is_error is True
    assert "could not be reached" in result.content[0].text


def test_real_crm_client_uses_crm_url() -> None:
    client = mcp_server.crm_client()
    assert str(client.base_url).startswith(mcp_server.CRM_URL)


def test_write_tool_hidden_when_writes_off() -> None:
    names = {t.name for t in asyncio.run(list_tools(READ_ONLY_SERVER)).tools}
    assert "update_ticket" not in names


def test_write_tool_listed_when_writes_on() -> None:
    tools = {t.name: t for t in asyncio.run(list_tools(WRITE_SERVER)).tools}
    assert "update_ticket" in tools
    assert tools["update_ticket"].annotations.read_only_hint is False
    assert tools["update_ticket"].annotations.destructive_hint is True


def test_update_ticket_sends_only_the_change(fake_crm: FakeCRM) -> None:
    result = asyncio.run(
        call("update_ticket", {"ticket_id": "T-1", "assignee": "Saranya"}, WRITE_SERVER)
    )
    assert result.is_error is False
    assert result.structured_content["assignee"] == "Saranya"
    assert len(fake_crm.requests) == 1
    request = fake_crm.requests[0]
    assert request.method == "PATCH"
    assert json.loads(request.content) == {"assignee": "Saranya"}


def test_real_crm_client_sends_the_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CRM_API_KEY", "test-key")
    client = mcp_server.crm_client()
    assert client.headers["X-API-Key"] == "test-key"


def test_real_crm_client_sends_no_key_when_none_is_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CRM_API_KEY", raising=False)
    client = mcp_server.crm_client()
    assert "X-API-Key" not in client.headers
