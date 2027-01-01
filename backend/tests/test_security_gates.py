"""Security gates for CleanOps rebuild."""
import os
import pytest

def test_guest_login_disabled_by_default(client, api_url):
    r = client.post(f"{api_url}/auth/guest", json={})
    # When ALLOW_GUEST_LOGIN is false (default), expect 403
    assert r.status_code in (403, 404, 422)

def test_health(client, base_url):
    r = client.get(f"{base_url}/health")
    assert r.status_code == 200
    assert r.json().get("service") == "CleanOps"


import uuid as _uuid


def test_api_health_and_ready(client, base_url):
    assert client.get(f"{base_url}/api/health").json()["ok"] is True
    r = client.get(f"{base_url}/api/ready")
    assert r.status_code == 200 and r.json()["mongo"] == "up"


def test_security_headers(client, base_url):
    r = client.get(f"{base_url}/api/health")
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    if r.json().get("env") == "production":
        assert "max-age" in r.headers.get("strict-transport-security", "")


def test_docs_hidden_in_production(client, base_url):
    env = client.get(f"{base_url}/health").json().get("env")
    if env != "production":
        pytest.skip("docs only hidden in production")
    assert client.get(f"{base_url}/docs").status_code == 404
    assert client.get(f"{base_url}/openapi.json").status_code == 404


def test_cors_never_wildcard_in_production(client, base_url):
    env = client.get(f"{base_url}/health").json().get("env")
    r = client.options(f"{base_url}/api/health", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    if env == "production":
        assert r.headers.get("access-control-allow-origin") not in ("*", "https://evil.example")


def test_wrong_password_401(client, api_url):
    r = client.post(f"{api_url}/auth/login", json={"email": f"nobody_{_uuid.uuid4().hex[:6]}@x.io", "password": "wrongpass123"})
    assert r.status_code == 401


def test_login_rate_limited_per_account_even_with_spoofed_xff(client, api_url):
    email = f"victim_{_uuid.uuid4().hex[:8]}@x.io"
    codes = []
    for i in range(14):
        # rotating spoofed left-most X-Forwarded-For must not reset the limit
        r = client.post(f"{api_url}/auth/login", json={"email": email, "password": "wrongpass123"},
                        headers={"X-Forwarded-For": f"10.0.0.{i}"})
        codes.append(r.status_code)
    assert 429 in codes, codes


def test_weak_password_rejected(client, api_url):
    r = client.post(f"{api_url}/auth/register", json={
        "email": f"weak_{_uuid.uuid4().hex[:6]}@x.io", "password": "short", "name": "W", "role": "client"})
    assert r.status_code in (400, 422, 429)


def test_protected_route_requires_token(client, api_url):
    assert client.get(f"{api_url}/auth/me").status_code == 401
    assert client.get(f"{api_url}/auth/me", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_owner_admin_full_access(client, api_url):
    email, pw = os.environ.get("OWNER_ADMIN_EMAIL"), os.environ.get("OWNER_ADMIN_PASSWORD")
    if not email or not pw:
        pytest.skip("OWNER_ADMIN_* not provided")
    r = client.post(f"{api_url}/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200
    tok = r.json()["token"]
    me = client.get(f"{api_url}/auth/me", headers={"Authorization": f"Bearer {tok}"}).json()["user"]
    assert me["role"] == "admin" and me["tier"] == "enterprise"
    assert "password_hash" not in me
    assert client.get(f"{api_url}/trust/audit?limit=1", headers={"Authorization": f"Bearer {tok}"}).status_code == 200
