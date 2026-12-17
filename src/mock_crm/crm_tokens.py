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


def role_from_token(token: str) -> str:
    """Resource server: check the token, then turn its scope into a role."""
    secret = os.environ.get("CRM_TOKEN_SECRET")
    if not secret:
        raise HTTPException(503, "The CRM has no token secret configured")

    try:
        claims = jwt.decode(token, secret, algorithms=[ALGORITHM], audience=AUDIENCE)
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Token has expired") from None
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Token is invalid") from None

    scopes = claims.get("scope", "").split()
    if "tickets:write" in scopes:
        return "write"
    if "tickets:read" in scopes:
        return "read"
    raise HTTPException(403, "Token has no CRM scope")
