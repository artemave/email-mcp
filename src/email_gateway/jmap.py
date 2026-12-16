import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

CORE = "urn:ietf:params:jmap:core"
MAIL = "urn:ietf:params:jmap:mail"
FASTMAIL_SESSION_URL = "https://api.fastmail.com/jmap/session"

READ_ONLY_METHOD_SUFFIXES = ("/get", "/query", "/changes", "/queryChanges")
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}
MAX_ATTEMPTS = 5
TIMEOUT_SECONDS = 120


class JmapError(Exception):
    pass


class WritableAccountError(JmapError):
    pass


class ForbiddenMethodError(JmapError):
    pass


class JmapMethodError(JmapError):
    def __init__(self, method: str, error: dict):
        super().__init__(f"{method}: {error['type']} {error.get('description', '')}".rstrip())
        self.type = error["type"]


@dataclass(frozen=True)
class Session:
    api_url: str
    account_id: str
    max_objects_in_get: int

    @classmethod
    def from_json(cls, data: dict) -> "Session":
        account_id = data["primaryAccounts"][MAIL]
        if not data["accounts"][account_id]["isReadOnly"]:
            raise WritableAccountError(
                "The JMAP session reports the mail account as writable; use a read-only API token"
            )
        return cls(
            api_url=data["apiUrl"],
            account_id=account_id,
            max_objects_in_get=data["capabilities"][CORE]["maxObjectsInGet"],
        )


def unpack_response(method: str, response: dict) -> dict:
    [[name, args, _call_id]] = response["methodResponses"]
    if name == "error":
        raise JmapMethodError(method, args)
    return args


class JmapClient:
    def __init__(self, session: Session, token: str):
        self.session = session
        self._token = token

    @classmethod
    def connect(cls, session_url: str, token: str) -> "JmapClient":
        return cls(Session.from_json(_http_json(session_url, token)), token)

    def call(self, method: str, args: dict) -> dict:
        if not method.endswith(READ_ONLY_METHOD_SUFFIXES):
            raise ForbiddenMethodError(method)
        body = {
            "using": [CORE, MAIL],
            "methodCalls": [[method, {"accountId": self.session.account_id, **args}, "0"]],
        }
        return unpack_response(method, _http_json(self.session.api_url, self._token, body))


def _http_json(url: str, token: str, body: dict | None = None) -> dict:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()

    for attempt in range(1, MAX_ATTEMPTS + 1):
        request = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in RETRYABLE_STATUSES or attempt == MAX_ATTEMPTS:
                raise JmapError(f"HTTP {error.code} from {url}: {error.read()[:1000]!r}") from error
            time.sleep(float(error.headers.get("Retry-After", 2**attempt)))
    raise AssertionError("unreachable")
