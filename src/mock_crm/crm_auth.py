"""How clients prove who they are to the CRM API."""

import os


def crm_headers() -> dict[str, str]:
    """Headers for calling the CRM: the user's token if we have one, else the API key."""
    token = os.environ.get("CRM_USER_TOKEN")
    if token:
        return {"Authorization": f"Bearer {token}"}
    key = os.environ.get("CRM_API_KEY")
    return {"X-API-Key": key} if key else {}
