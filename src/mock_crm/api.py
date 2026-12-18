"""HTTP API for the Mock CRM."""

import logging
import os
import secrets

from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError

from mock_crm.crm_tokens import role_from_token, user_from_token
from mock_crm.errors import format_errors
from mock_crm.models import (
    Customer,
    CustomerSummary,
    CustomerTotal,
    Order,
    Status,
    Ticket,
    TicketCreate,
    TicketUpdate,
)
from mock_crm.services import (
    create_ticket,
    customer_order_total,
    find_tickets,
    get_customer,
    get_ticket,
    orders_by_customer,
    summarize_customer,
    update_ticket,
)

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
bearer = HTTPBearer(auto_error=False)


def caller_role(
    api_key: str | None = Security(api_key_header),
    token: HTTPAuthorizationCredentials | None = Security(bearer),
) -> str:
    """Who is calling: 'write' or 'read', from a bearer token or an API key. Rejects unknown ones."""
    if token is not None:
        return role_from_token(token.credentials)
    keys = {
        "write": os.environ.get("CRM_WRITE_KEY"),
        "read": os.environ.get("CRM_READ_KEY"),
    }
    configured = {role: key for role, key in keys.items() if key}
    if not configured:
        raise HTTPException(status_code=503, detail="The CRM has no API key configured")
    for role, key in configured.items():
        if api_key is not None and secrets.compare_digest(api_key, key):
            return role
    raise HTTPException(status_code=401, detail="Missing or invalid API key")


def require_write(role: str = Depends(caller_role)) -> None:
    """Reject the request unless the caller's key may change data."""
    if role != "write":
        raise HTTPException(status_code=403, detail="This caller can only read")


def caller_name(token: HTTPAuthorizationCredentials | None = Security(bearer)) -> str:
    """Who to record in the audit log: the token's user, or 'api-key'."""
    if token is not None:
        return user_from_token(token.credentials)
    return "api-key"


app = FastAPI(
    title="Mock CRM",
    description="A Mock Enterprise CRM for AI Integration practice.",
    dependencies=[Depends(caller_role)],
)


def require_customer(customer_id: str) -> Customer:
    """Return the customer, or raise a 404 if it doesn't exist."""
    customer = get_customer(customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail=f"Customer {customer_id} not found")
    return customer


@app.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    """Report that the service is running."""
    return {"status": "ok"}


@app.get(
    "/tickets/{ticket_id}",
    tags=["tickets"],
    responses={404: {"description": "No ticket with that ID"}},
)
async def read_ticket(ticket_id: str) -> Ticket:
    """Return the Ticket with the given ID.

    Responds 404 if no such ticket exists.
    """
    ticket = get_ticket(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found")
    return ticket


@app.get(
    "/tickets",
    tags=["tickets"],
)
async def search_tickets(status: Status, min_priority: int = 1) -> list[str]:
    """Return list of Ticket ids with a given status, at or above a minimum priority.

    Returns an empty list if no tickets match."""
    return find_tickets(status, min_priority)


@app.get(
    "/customers/{customer_id}",
    tags=["customers"],
    responses={404: {"description": "No Customer with that ID"}},
)
async def read_customer(customer_id: str) -> Customer:
    """Return Customer details by its ID. Responds 404 if no such customer exists."""

    return require_customer(customer_id)


@app.get(
    "/customers/{customer_id}/summary",
    tags=["customers"],
    responses={404: {"description": "No Customer with that ID"}},
)
async def read_customer_summary(customer_id: str) -> CustomerSummary:
    """Return Customer ticket summary details from Customer ID.

    Responds 404 if no such customer exists.
    """
    require_customer(customer_id)
    return summarize_customer(customer_id)


@app.get(
    "/customers/{customer_id}/orders",
    tags=["customers"],
    responses={404: {"description": "No Customer with that ID"}},
)
async def read_customer_orders(customer_id: str) -> list[Order]:
    """Return Customer list of orders from their Customer ID.

    Responds 404 if no such customer exists.
    """
    require_customer(customer_id)
    return orders_by_customer().get(customer_id, [])


@app.get(
    "/customers/{customer_id}/total",
    tags=["customers"],
    responses={404: {"description": "No Customer with that ID"}},
)
async def read_customer_total(customer_id: str) -> CustomerTotal:
    """Return Customer total spent from their ID.

    Responds 404 if no such customer exists.
    """
    require_customer(customer_id)
    return CustomerTotal(
        customer=customer_id,
        total=customer_order_total(customer_id),
    )


@app.post(
    "/tickets",
    tags=["tickets"],
    status_code=201,
    responses={404: {"description": "No Customer with that ID"}},
    dependencies=[Depends(require_write)],
)
async def open_ticket(new: TicketCreate, who: str = Depends(caller_name)) -> Ticket:
    """Open a new ticket for an existing customer. Server assigns the ticket ID; New ticket starts as open status with no assignee.

    Responds 404 if no such customer exists.
    """

    require_customer(new.customer)
    ticket = create_ticket(new)
    logger.info("Ticket %s opened by %s", ticket.id, who)
    return ticket


@app.patch(
    "/tickets/{ticket_id}",
    tags=["tickets"],
    responses={
        404: {"description": "No ticket with that ID"},
        422: {"description": "The update breaks a ticket rule"},
    },
    dependencies=[Depends(require_write)],
)
async def change_ticket(
    ticket_id: str, changes: TicketUpdate, who: str = Depends(caller_name)
) -> Ticket:
    """Apply a partial update to a ticket's status and/or assignee.

    Responds 404 if the ticket doesn't exist, and 422 if the change breaks
    a ticket rule, such as closing a ticket with no assignee.
    """
    try:
        updated = update_ticket(ticket_id, changes)
    except ValidationError as e:
        raise HTTPException(status_code=422, detail=format_errors(e)) from e
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found")

    logger.info(
        "Ticket %s updated by %s: %s",
        ticket_id,
        who,
        changes.model_dump(exclude_unset=True),
    )
    return updated
