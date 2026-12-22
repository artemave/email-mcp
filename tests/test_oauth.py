import base64
import hashlib
import http.client
import json
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from email_gateway import server as mcp_server
from email_gateway.archive import Archive
from email_gateway.oauth import OAuth
from test_server import serving

PUBLIC_URL = "https://mail.example.org"
TOKEN = "a sign-in token of at least 32 characters"
REDIRECT = "https://chatgpt.com/connector_platform_oauth_redirect"
VERIFIER = "a-code-verifier-that-is-long-enough-for-pkce-0123456789"
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
INITIALIZE = json.dumps(
    {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
    }
)


class Server:
    def __init__(self, url):
        parts = urlsplit(url)
        self.host, self.port = parts.hostname, parts.port

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection(self.host, self.port)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        result = response.status, dict(response.getheaders()), response.read().decode()
        connection.close()
        return result

    def form(self, path, fields):
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        return self.request("POST", path, urlencode(fields), headers)

    def mcp(self, bearer=None):
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if bearer:
            headers["Authorization"] = f"Bearer {bearer}"
        return self.request("POST", "/mcp", INITIALIZE, headers)[0]

    def register(self, redirect_uris=(REDIRECT,)):
        status, _, body = self.request(
            "POST", "/register", json.dumps({"redirect_uris": list(redirect_uris)}), {"Content-Type": "application/json"}
        )
        return status, json.loads(body)

    def sign_in(self, client_id, token=TOKEN, **overrides):
        fields = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": REDIRECT,
            "code_challenge": CHALLENGE,
            "code_challenge_method": "S256",
            "state": "xyz",
            "resource": f"{PUBLIC_URL}/mcp",
            "token": token,
            **overrides,
        }
        return self.form("/authorize", fields)

    def code(self, client_id):
        _, headers, _ = self.sign_in(client_id)
        return parse_qs(urlsplit(headers["location"]).query)["code"][0]

    def tokens(self, **fields):
        status, _, body = self.form("/token", fields)
        return status, json.loads(body)


@pytest.fixture
def server(tmp_path):
    Archive(tmp_path / "archive.db").close()
    with serving(mcp_server.app(tmp_path / "archive.db", PUBLIC_URL, TOKEN)) as url:
        yield Server(url)


@pytest.fixture
def client_id(server):
    return server.register()[1]["client_id"]


def exchange(server, client, code, **overrides):
    fields = {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": client,
        "redirect_uri": REDIRECT,
        "code_verifier": VERIFIER,
        "resource": f"{PUBLIC_URL}/mcp",
        **overrides,
    }
    return server.tokens(**fields)


def test_publishes_oauth_metadata(server):
    _, _, resource = server.request("GET", "/.well-known/oauth-protected-resource/mcp")
    assert json.loads(resource) == {"resource": f"{PUBLIC_URL}/mcp", "authorization_servers": [PUBLIC_URL]}
    _, _, body = server.request("GET", "/.well-known/oauth-authorization-server")
    metadata = json.loads(body)
    assert metadata["issuer"] == PUBLIC_URL
    assert metadata["code_challenge_methods_supported"] == ["S256"]
    assert metadata["registration_endpoint"] == f"{PUBLIC_URL}/register"


def test_mcp_without_a_token_points_clients_to_the_sign_in(server):
    status, headers, _ = server.request("POST", "/mcp", INITIALIZE, {"Content-Type": "application/json"})
    assert status == 401
    assert headers["www-authenticate"] == (
        f'Bearer resource_metadata="{PUBLIC_URL}/.well-known/oauth-protected-resource/mcp"'
    )


def test_the_token_itself_is_a_bearer(server):
    assert server.mcp(TOKEN) == 200
    assert server.mcp("not the token") == 401


def test_sign_in_page_names_the_client(server, client_id):
    query = urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": REDIRECT,
            "code_challenge": CHALLENGE,
            "code_challenge_method": "S256",
        }
    )
    status, headers, page = server.request("GET", f"/authorize?{query}")
    assert status == 200
    assert "let chatgpt.com read your email archive" in page
    assert "frame-ancestors 'none'" in headers["content-security-policy"]


def test_full_sign_in_and_refresh(server, client_id):
    status, headers, _ = server.sign_in(client_id)
    assert status == 302
    redirect = urlsplit(headers["location"])
    params = parse_qs(redirect.query)
    assert f"{redirect.scheme}://{redirect.netloc}{redirect.path}" == REDIRECT
    assert params["state"] == ["xyz"] and params["iss"] == [PUBLIC_URL]

    status, tokens = exchange(server, client_id, params["code"][0])
    assert status == 200
    assert server.mcp(tokens["access_token"]) == 200

    status, renewed = server.tokens(
        grant_type="refresh_token", refresh_token=tokens["refresh_token"], client_id=client_id
    )
    assert status == 200
    assert server.mcp(renewed["access_token"]) == 200


def test_wrong_token_does_not_sign_in(server, client_id):
    status, headers, page = server.sign_in(client_id, token="wrong")
    assert status == 401 and "location" not in headers
    assert "not the token" in page


@pytest.mark.parametrize(
    "overrides",
    [
        {"redirect_uri": "https://attacker.example/callback"},
        {"code_challenge_method": "plain"},
        {"code_challenge": ""},
        {"resource": "https://other.example/mcp"},
    ],
)
def test_sign_in_rejects_unsafe_requests(server, client_id, overrides):
    status, headers, _ = server.sign_in(client_id, **overrides)
    assert status == 400 and "location" not in headers


def test_registration_only_accepts_known_redirects(server):
    assert server.register(["https://attacker.example/cb"])[0] == 400
    assert server.register([])[0] == 400


@pytest.mark.parametrize(
    "overrides",
    [
        {"code_verifier": "another-verifier-of-sufficient-length-0123456789"},
        {"redirect_uri": "https://claude.ai/api/mcp/auth_callback"},
        {"client_id": "another-client"},
        {"resource": "https://other.example/mcp"},
    ],
)
def test_codes_are_bound_to_their_request(server, client_id, overrides):
    status, body = exchange(server, client_id, server.code(client_id), **overrides)
    assert (status, body) == (400, {"error": "invalid_grant"})


def test_tokens_are_not_interchangeable(server, client_id):
    _, tokens = exchange(server, client_id, server.code(client_id))
    assert server.mcp(tokens["refresh_token"]) == 401
    status, _ = server.tokens(grant_type="refresh_token", refresh_token=tokens["access_token"], client_id=client_id)
    assert status == 400
    status, _ = server.tokens(
        grant_type="refresh_token", refresh_token=tokens["refresh_token"], client_id="another-client"
    )
    assert status == 400


def test_expired_codes_and_tokens_are_refused(server, client_id):
    gate = OAuth(None, PUBLIC_URL, TOKEN)
    expired_code = gate.sign(
        {"kind": "code", "client_id": client_id, "redirect_uri": REDIRECT, "challenge": CHALLENGE}, -1
    )
    assert exchange(server, client_id, expired_code)[0] == 400
    assert server.mcp(gate.sign({"kind": "access"}, -1)) == 401


def test_a_new_token_signs_every_client_out(server):
    old = OAuth(None, PUBLIC_URL, "the previous sign-in token, also 32+ characters")
    assert server.mcp(old.sign({"kind": "access"}, 3600)) == 401


def test_unsupported_grant_types_are_refused(server):
    assert server.tokens(grant_type="password", username="a", password="b") == (
        400,
        {"error": "unsupported_grant_type"},
    )


def test_short_tokens_are_refused():
    with pytest.raises(ValueError, match="at least 32"):
        OAuth(None, PUBLIC_URL, "short")
