"""MCP server for the mock CRM: its tools, for any MCP client (Claude Desktop, Claude Code, your own agent)."""

import logging
import os
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from mock_crm.agent.tools import (
    GetCustomerInput,
    GetTicketInput,
    SearchTicketsInput,
    run_get_customer,
    run_get_ticket,
    run_search_tickets,
)

logger = logging.getLogger(__name__)

CRM_URL = os.environ.get("CRM_URL", "http://127.0.0.1:8000")

READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

server = MCPServer(
    "mock-crm",
    instructions="Tools for a support team's CRM. Ticket IDs look like T-1; customer IDs look like C-1.",
)


def crm_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=CRM_URL, timeout=5.0)


async def call_crm(
    run: Callable[[httpx.AsyncClient, Any], Awaitable[Any]], args: BaseModel
) -> Any:
    """Run one CRM call, turning failures into errors the model can read safely."""
    try:
        async with crm_client() as crm:
            return await run(crm, args)
    except httpx.HTTPStatusError as e:
        if e.response.status_code < 500:
            try:
                detail = e.response.json().get("detail", "request rejected")
            except ValueError:
                detail = "request rejected"
            raise ToolError(
                f"CRM rejected the request ({e.response.status_code}): {detail}"
            ) from None
        logger.error("CRM error %s: %s", e.response.status_code, e.response.text[:500])
        raise ToolError(
            "The CRM had an internal error. Tell the user to try again later."
        ) from None
    except httpx.RequestError as e:
        raise ToolError(
            f"The CRM could not be reached ({type(e).__name__}). Do not retry."
        ) from None
    except Exception:
        logger.exception("Unexpected error calling the CRM")
        raise ToolError("Unexpected server error. Do not retry.") from None


TicketId = Annotated[
    str, Field(pattern=r"^T-\d+$", description="Ticket ID, for example 'T-1'")
]
CustomerId = Annotated[
    str, Field(pattern=r"^C-\d+$", description="Customer ID, for example 'C-1'")
]
Status = Literal["open", "closed", "pending"]


@server.tool(
    name="get_ticket",
    description=(
        "Fetch one support ticket by ID. Returns its customer, status, priority "
        "(1 = low, 5 = urgent) and assignee. Use when the user names a specific ticket."
    ),
    annotations=READ_ONLY,
)
async def get_ticket(ticket_id: TicketId) -> dict[str, Any]:
    return await call_crm(run_get_ticket, GetTicketInput(ticket_id=ticket_id))


@server.tool(
    name="search_tickets",
    description=(
        "Find ticket IDs by status and/or minimum priority. Returns a list of IDs only; "
        "use get_ticket for details."
    ),
    annotations=READ_ONLY,
)
async def search_tickets(
    status: Annotated[
        Status | None, Field(description="Only tickets with this status")
    ] = None,
    min_priority: Annotated[
        int | None,
        Field(
            ge=1,
            le=5,
            description="Only tickets at or above this priority (1 = low, 5 = urgent)",
        ),
    ] = None,
) -> list[str]:
    return await call_crm(
        run_search_tickets, SearchTicketsInput(status=status, min_priority=min_priority)
    )


@server.tool(
    name="get_customer",
    description=(
        "Fetch Customer detail by ID. Returns customer name, email and tier. "
        "Use this when the user asks about a specific customer's account details."
    ),
    annotations=READ_ONLY,
)
async def get_customer(customer_id: CustomerId) -> dict[str, Any]:
    return await call_crm(run_get_customer, GetCustomerInput(customer_id=customer_id))


def main() -> None:
    """Run the server over stdio, for an AI app on this computer."""
    logging.basicConfig(level=logging.INFO)
    server.run()


if __name__ == "__main__":
    main()
