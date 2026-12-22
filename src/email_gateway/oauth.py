import base64
import hashlib
import hmac
import html
import json
import secrets
import time
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route, Router
from starlette.types import ASGIApp, Receive, Scope, Send

# Codes only ever go to these, so that a forged sign-in link can't send one elsewhere.
REDIRECT_PREFIXES = ("https://chatgpt.com/", "https://claude.ai/")
MIN_TOKEN_LENGTH = 32
CODE_SECONDS = 60
ACCESS_SECONDS = 60 * 60
REFRESH_SECONDS = 90 * 24 * 60 * 60
MAX_FORM = 1 << 16
PAGE_SECURITY = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"
SIGN_IN = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>Email gateway</title>
<style>
  body {{ font: 16px/1.5 system-ui, sans-serif; max-width: 24rem; margin: 4rem auto; padding: 0 1rem; }}
  input, button {{ font: inherit; width: 100%; box-sizing: border-box; margin-top: 0.5rem; padding: 0.5rem; }}
</style>
<h1>Email gateway</h1>
<p>{message}</p>
<form method="post">{fields}
  <input type="password" name="token" aria-label="Token" placeholder="Token" autofocus required>
  <button>Allow</button>
</form>
"""


class InvalidGrant(Exception):
    pass


class OAuth:
    """Signs MCP clients in with the gateway's token, and admits only requests bearing it or an access token.

    Codes and tokens are signed with a key derived from the token rather than stored, so they outlive restarts
    and a new token signs every client out.
    """

    def __init__(self, app: ASGIApp, public_url: str, token: str):
        if len(token) < MIN_TOKEN_LENGTH:
            raise ValueError(f"The sign-in token must be at least {MIN_TOKEN_LENGTH} characters long")
        self.app = app
        self.public_url = public_url
        self.token = token
        self.key = hmac.digest(token.encode(), b"email-gateway oauth", "sha256")
        self.resource = f"{public_url}/mcp"
        self.resource_metadata = f"{public_url}/.well-known/oauth-protected-resource/mcp"
        self.router = Router(
            routes=[
                Route(urlsplit(self.resource_metadata).path, self.protected_resource),
                Route("/.well-known/oauth-protected-resource", self.protected_resource),
                Route("/.well-known/oauth-authorization-server", self.authorization_server),
                Route("/authorize", self.authorize, methods=["GET", "POST"]),
                Route("/token", self.issue, methods=["POST"]),
                Route("/register", self.register, methods=["POST"]),
            ]
        )
        self.paths = {route.path for route in self.router.routes}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
        elif scope["path"] in self.paths:
            await self.router(scope, receive, send)
        elif self.bearer_allowed(Request(scope).headers.get("authorization", "")):
            await self.app(scope, receive, send)
        else:
            challenge = f'Bearer resource_metadata="{self.resource_metadata}"'
            await Response(status_code=401, headers={"www-authenticate": challenge})(scope, receive, send)

    def bearer_allowed(self, authorization: str) -> bool:
        bearer = authorization.removeprefix("Bearer ")
        if hmac.compare_digest(bearer.encode(), self.token.encode()):
            return True
        try:
            self.verify(bearer, "access")
        except InvalidGrant:
            return False
        return True

    def sign(self, claims: dict[str, Any], seconds: int) -> str:
        payload = base64.urlsafe_b64encode(json.dumps({**claims, "exp": time.time() + seconds}).encode())
        return (payload + b"." + base64.urlsafe_b64encode(hmac.digest(self.key, payload, "sha256"))).decode()

    def verify(self, signed: str, kind: str) -> dict[str, Any]:
        payload, _, mac = signed.encode().partition(b".")
        if not hmac.compare_digest(base64.urlsafe_b64encode(hmac.digest(self.key, payload, "sha256")), mac):
            raise InvalidGrant
        claims: dict[str, Any] = json.loads(base64.urlsafe_b64decode(payload))
        if claims["kind"] != kind or claims["exp"] <= time.time():
            raise InvalidGrant
        return claims

    async def protected_resource(self, _request: Request) -> Response:
        return JSONResponse({"resource": self.resource, "authorization_servers": [self.public_url]})

    async def authorization_server(self, _request: Request) -> Response:
        return JSONResponse(
            {
                "issuer": self.public_url,
                "authorization_endpoint": f"{self.public_url}/authorize",
                "token_endpoint": f"{self.public_url}/token",
                "registration_endpoint": f"{self.public_url}/register",
                "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code", "refresh_token"],
                "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["none"],
                # Gets ChatGPT's stable redirect URI rather than one per connector.
                "authorization_response_iss_parameter_supported": True,
            }
        )

    async def authorize(self, request: Request) -> Response:
        """Shows the sign-in page, or with the right token sends the client a code."""
        if request.method == "GET":
            params, token = dict(request.query_params), None
        else:
            params = await _form(request)
            token = params.pop("token", "")
        if error := self.authorization_error(params):
            return _page(400, error, {})
        if token is None:
            host = urlsplit(params["redirect_uri"]).hostname
            return _page(200, f"Paste the email gateway's token to let {host} read your email archive.", params)
        if not hmac.compare_digest(token.encode(), self.token.encode()):
            return _page(401, "That's not the token.", params)
        code = self.sign(
            {
                "kind": "code",
                "client_id": params["client_id"],
                "redirect_uri": params["redirect_uri"],
                "challenge": params["code_challenge"],
            },
            CODE_SECONDS,
        )
        answer = {"code": code, "state": params.get("state"), "iss": self.public_url}
        query = urlencode({key: value for key, value in answer.items() if value is not None})
        redirect_uri = params["redirect_uri"]
        return RedirectResponse(f"{redirect_uri}{'&' if '?' in redirect_uri else '?'}{query}", status_code=302)

    def authorization_error(self, params: dict[str, str]) -> str | None:
        if not params.get("redirect_uri", "").startswith(REDIRECT_PREFIXES):
            return "The redirect_uri must be on chatgpt.com or claude.ai."
        if (
            params.get("response_type") != "code"
            or params.get("code_challenge_method") != "S256"
            or not params.get("code_challenge")
            or not params.get("client_id")
        ):
            return "The request needs response_type=code, a client_id and an S256 code_challenge."
        if params.get("resource", self.resource) != self.resource:
            return f"The resource must be {self.resource}."
        return None

    async def issue(self, request: Request) -> Response:
        params = await _form(request)
        match params.get("grant_type"):
            case "authorization_code":
                grant_kind = "code"
            case "refresh_token":
                grant_kind = "refresh"
            case _:
                return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)
        try:
            grant = self.granted(params, grant_kind)
        except InvalidGrant:
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        tokens = {
            "access_token": self.sign({"kind": "access"}, ACCESS_SECONDS),
            "token_type": "Bearer",
            "expires_in": ACCESS_SECONDS,
            "refresh_token": self.sign({"kind": "refresh", "client_id": grant["client_id"]}, REFRESH_SECONDS),
        }
        return JSONResponse(tokens, headers={"cache-control": "no-store"})

    def granted(self, params: dict[str, str], kind: str) -> dict[str, Any]:
        """The verified code or refresh token of a token request."""
        if kind == "code":
            grant = self.verify(params.get("code", ""), "code")
            if (
                grant["redirect_uri"] != params.get("redirect_uri")
                or grant["challenge"] != _s256(params.get("code_verifier", ""))
                or params.get("resource", self.resource) != self.resource
            ):
                raise InvalidGrant
        else:
            grant = self.verify(params.get("refresh_token", ""), "refresh")
        if grant["client_id"] != params.get("client_id"):
            raise InvalidGrant
        return grant

    async def register(self, request: Request) -> Response:
        redirect_uris = json.loads(await _body(request) or b"{}").get("redirect_uris") or []
        if not redirect_uris or not all(
            isinstance(uri, str) and uri.startswith(REDIRECT_PREFIXES) for uri in redirect_uris
        ):
            return JSONResponse({"error": "invalid_redirect_uri"}, status_code=400)
        client = {
            "client_id": secrets.token_urlsafe(),
            "client_id_issued_at": int(time.time()),
            "redirect_uris": redirect_uris,
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
        }
        return JSONResponse(client, status_code=201)


def _s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


async def _body(request: Request) -> bytes:
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_FORM:
            break
    return body[:MAX_FORM]


async def _form(request: Request) -> dict[str, str]:
    return {key: values[-1] for key, values in parse_qs((await _body(request)).decode()).items()}


def _page(status: int, message: str, params: dict[str, str]) -> Response:
    fields = "".join(
        f'\n  <input type="hidden" name="{html.escape(name)}" value="{html.escape(value)}">'
        for name, value in params.items()
    )
    page = SIGN_IN.format(message=html.escape(message), fields=fields) if params else f"<p>{html.escape(message)}"
    return HTMLResponse(page, status_code=status, headers={"content-security-policy": PAGE_SECURITY})
