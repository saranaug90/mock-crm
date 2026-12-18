from mock_crm.crm_auth import crm_headers


def test_user_token_is_preferred(monkeypatch):
    monkeypatch.setenv("CRM_API_KEY", "a-key")
    monkeypatch.setenv("CRM_USER_TOKEN", "a-token")
    assert crm_headers() == {"Authorization": "Bearer a-token"}


def test_api_key_without_user_token(monkeypatch):
    monkeypatch.setenv("CRM_API_KEY", "a-key")
    monkeypatch.delenv("CRM_USER_TOKEN", raising=False)
    assert crm_headers() == {"X-API-Key": "a-key"}
