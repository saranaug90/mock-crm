"""Bearer tokens for the CRM: issue them (demo authorization server) and check them."""

import os
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import HTTPException

AUDIENCE = "mock-crm"
ALGORITHM = "HS256"


def issue_token(sub: str, scope: str, secret: str, minutes: int = 15) -> str:
    """Demo authorization server: sign a token for one user and scope."""
    claims = {
        "sub": sub,
        "aud": AUDIENCE,
        "scope": scope,
        "exp": datetime.now(UTC) + timedelta(minutes=minutes),
    }
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def check_token(token: str) -> dict:
    """Verify the token and return its claims. Raises 401 if it isn't valid, 503 if no secret."""
    secret = os.environ.get("CRM_TOKEN_SECRET")
    if not secret:
        raise HTTPException(503, "The CRM has no token secret configured")
    try:
        return jwt.decode(token, secret, algorithms=[ALGORITHM], audience=AUDIENCE)
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Token has expired") from None
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Token is invalid") from None


def role_from_token(token: str) -> str:
    """The caller's role, from the scope of a valid token."""
    scopes = check_token(token).get("scope", "").split()
    if "tickets:write" in scopes:
        return "write"
    if "tickets:read" in scopes:
        return "read"
    raise HTTPException(403, "Token has no CRM scope")


def user_from_token(token: str) -> str:
    """Who a valid token is for: its 'sub' claim."""
    return check_token(token).get("sub", "unknown")
