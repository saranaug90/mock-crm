"""How clients prove who they are to the CRM API."""

import os


def crm_headers() -> dict[str, str]:
    """The X-API-Key header, from CRM_API_KEY in this program's environment (empty if it isn't set)."""
    key = os.environ.get("CRM_API_KEY")
    return {"X-API-KEY": key} if key else {}
