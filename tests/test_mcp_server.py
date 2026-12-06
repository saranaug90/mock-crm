"""Tests for the MCP server, using the in-process client and a fake CRM."""

import asyncio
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
}  # match your API's fields


class FakeCRM:
    """Answers like the CRM API, and records every request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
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


async def list_tools() -> Any:
    async with Client(mcp_server.server) as client:
        return await client.list_tools()


async def call(name: str, args: dict[str, Any]) -> Any:
    async with Client(mcp_server.server) as client:
        return await client.call_tool(name, args)


def test_lists_read_only_tools(fake_crm: FakeCRM) -> None:
    tools = {t.name: t for t in asyncio.run(list_tools()).tools}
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
