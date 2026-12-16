import re
from collections.abc import Iterator
from urllib.parse import parse_qsl, unquote, urlsplit

COMPONENT_SEPARATORS = re.compile(r"[/?&=#;]")
URL =re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
TRAILING_PUNCTUATION = ".,;:!?)]}'\""

AUTH_WORDS = re.compile(
    r"reset|recover|verif|confirm|activat|log-?in|log_in|logon|sign-?in|sign_in|signon|magic"
    r"|password|passwd|one-?time|otp|2fa|mfa|auth|token|session|sso|unlock|invit|validat"
    r"|r[ée]initialis|mot-?de-?passe|connexion",
    re.IGNORECASE,
)

SENSITIVE_PARAMS = frozenset(
    {
        "token", "access_token", "id_token", "refresh_token", "auth", "auth_token", "authtoken",
        "code", "otp", "key", "apikey", "api_key", "sig", "signature", "secret", "session",
        "sessionid", "session_id", "sid", "ticket", "hash", "nonce", "magic", "login_token",
        "reset_token", "password", "pwd", "jwt",
    }
)  # fmt: skip


def find_urls(text: str) -> Iterator[tuple[int, int]]:
    for match in URL.finditer(text):
        end = match.end()
        while text[end - 1] in TRAILING_PUNCTUATION:
            end -= 1
        yield match.start(), end


def host(url: str) -> str:
    return urlsplit(url).hostname or ""


def has_sensitive_param(url: str) -> bool:
    parts = urlsplit(url)
    params = parse_qsl(parts.query) + parse_qsl(parts.fragment)
    return any(name.lower() in SENSITIVE_PARAMS and value for name, value in params)


def has_token(url: str, min_length: int) -> bool:
    parts = urlsplit(url)
    components = COMPONENT_SEPARATORS.split(f"{parts.path}?{parts.query}#{parts.fragment}")
    return any(_looks_like_token(unquote(c), min_length) for c in components)


def mentions_auth(url: str) -> bool:
    return bool(AUTH_WORDS.search(unquote(url)))


def _looks_like_token(value: str, min_length: int) -> bool:
    if value.isdigit():
        return len(value) >= max(min_length, 20)
    if len(value) < min_length:
        return False
    if any(c.isdigit() for c in value) and any(c.isalpha() for c in value):
        return True
    return sum(c.isupper() for c in value) >= 3 and sum(c.islower() for c in value) >= 3
