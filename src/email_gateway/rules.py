import re
from dataclasses import dataclass, field
from typing import Literal

from email_gateway import urls

Decision = Literal["SAFE", "REDACT", "QUARANTINE"]

CODE_KEYWORDS = re.compile(
    r"\b(?:code|passcode|pin|otp|one[- ]time|verification|verify|security|authenticat\w*|2fa"
    r"|two[- ]factor|2-step|confirmation|vérification|sécurité|usage unique|authentification"
    r"|код\w*|подтвержд\w*|проверочн\w*|одноразов\w*|парол\w*|авторизац\w*)\b",
    re.IGNORECASE,
)
NOT_CODE_KEYWORDS = re.compile(r"code postal|postal code|post ?code|zip code", re.IGNORECASE)
CODE = re.compile(
    r"(?<![\w.,/#№-])"
    r"(?:[A-Z]{1,3}-)?"
    r"(?:\d{4,10}"
    r"|\d{2,4}(?:[ -]\d{2,4}){1,3}"
    r"|(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{4,10}"
    r"|(?=[A-Z0-9-]*\d)(?=[A-Z0-9-]*[A-Z])[A-Z0-9]{2,5}(?:-[A-Z0-9]{2,5}){1,3})"
    r"(?!\w|[.,/-]\w)"
)
CODE_KEYWORD_DISTANCE = 80
LABELLED_CODE = re.compile(
    r"(?i:\b(?:code|passcode|pin|код\w*)\b(?: below)?)"
    r"\s*(?:[:：]|(?i:\bis\b|\best\b|—|–))?\s*"
    r"(?P<value>[A-Z0-9][A-Z0-9-]{2,38}[A-Z0-9])(?![\w-])"
)

PASSWORD = re.compile(
    r"(?:password|passwd|pwd|passcode|mot de passe|mdp|пароль)"
    r"\s*(?:[:=：]|\bis\b|\best\b|c'est|это|—|–)\s*"
    r"(?P<value>[^\s<>]{3,64})",
    re.IGNORECASE,
)

KNOWN_KEYS = re.compile(
    r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"
    r"|\bgh[pousr]_[A-Za-z0-9]{36,}"
    r"|\bgithub_pat_\w{22,}"
    r"|\bglpat-[\w-]{20,}"
    r"|\bxox[abprs]-[A-Za-z0-9-]{10,}"
    r"|\b[sr]k_live_\w{16,}"
    r"|\bsk-ant-[\w-]{20,}"
    r"|\bsk-[A-Za-z0-9_-]{20,}"
    r"|\bAIza[0-9A-Za-z_-]{35}"
    r"|\bnpm_[A-Za-z0-9]{36}"
    r"|\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}"
    r"|\bBearer\s+[\w.~+/-]{20,}=*"
)
LABELLED_SECRET = re.compile(
    r"(?:api[_ -]?key|api[_ -]?secret|secret[_ -]?key|access[_ -]?key|access[_ -]?token"
    r"|auth[_ -]?token|client[_ -]?secret|token|secret)"
    r"\s*[:=]\s*[\"']?(?P<value>[\w./+=-]{12,})",
    re.IGNORECASE,
)

ALWAYS_QUARANTINE = {
    "recovery codes": re.compile(
        r"recovery codes?|backup codes?|codes? de (?:récupération|secours)"
        r"|резервн\w* код\w*|код\w* восстановлени\w*",
        re.IGNORECASE,
    ),
    "seed phrase": re.compile(
        r"seed phrase|recovery phrase|secret recovery|mnemonic phrase|фраз\w* восстановлени\w*",
        re.IGNORECASE,
    ),
    "private key": re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----"),
}

AUTH_SUBJECT = re.compile(
    r"password|passcode|verification|vérification|верификац|verify your"
    r"|confirm your (?:e-?mail|account|address"
    r"|registration|identity|sign|login)|sign[- ]?in|log[- ]?in|sign[- ]?up|one[- ]time"
    r"|(?:security|access|confirmation|login|sign-in|authentication) code"
    r"|magic link|activate your|account activation|2fa|two[- ]factor|2-step"
    r"|authenticat|reset|recover|is your .{0,30}code|your .{0,20}code"
    r"|mot de passe|code de (?:vérification|sécurité|connexion|confirmation|validation|accès)"
    r"|vérifi(?:ez|cation de) votre|confirmez votre|connexion|réinitialis|activ(?:ez|ation de) votre"
    r"|парол|код (?:подтверждения|для входа|доступа|верификации|авторизации|безопасности)"
    r"|подтверд\w* (?:почт|e-?mail|адрес|регистрац|аккаунт|учетн|вход)|вход|восстановлен"
    r"|активац|авторизац|одноразов",
    re.IGNORECASE,
)
AUTH_BODY = re.compile(
    r"(?:confirm|verify|validate) your (?:e-?mail|account|address|registration|identity)"
    r"|activate your account|reset your password|password reset|(?:sign|log) ?in link"
    r"|click (?:on )?the (?:link|button) below to (?:confirm|verify|activate|reset|sign in|log in)"
    r"|(?:confirmer|valider|vérifier) votre (?:adresse|compte|inscription|e-?mail)"
    r"|activer votre compte|réinitialiser votre mot de passe|lien de connexion"
    r"|подтверд\w* (?:адрес|регистрац|почт|e-?mail|аккаунт|учетн)|для активации|активировать"
    r"|восстановлени\w* (?:пароля|доступа)|сбросить пароль|ссылк\w* для входа",
    re.IGNORECASE,
)
STRICT_TOKEN_LENGTH = 16
LENIENT_TOKEN_LENGTH = 8


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    replacement: str


@dataclass(frozen=True)
class Analysis:
    subject: list[Span] = field(default_factory=list)
    body: list[Span] = field(default_factory=list)
    quarantine: list[str] = field(default_factory=list)

    @property
    def decision(self) -> Decision:
        if self.quarantine:
            return "QUARANTINE"
        if self.subject or self.body:
            return "REDACT"
        return "SAFE"


def analyse(subject: str, body: str, automated: bool) -> Analysis:
    auth_email = bool(AUTH_SUBJECT.search(subject))
    auth_wording = auth_email or bool(AUTH_BODY.search(body))
    subject_spans = _merge(
        _secret_spans(subject) + _link_spans(subject, automated, auth_email, auth_wording)
    )
    body_spans = _merge(_secret_spans(body) + _link_spans(body, automated, auth_email, auth_wording))

    quarantine = [
        reason
        for reason, pattern in ALWAYS_QUARANTINE.items()
        if pattern.search(subject) or pattern.search(body)
    ]
    if auth_email and not (subject_spans or body_spans):
        quarantine.append("authentication email without a located secret")
    return Analysis(subject_spans, body_spans, quarantine)


def redact(text: str, spans: list[Span]) -> str:
    out = []
    position = 0
    for span in spans:
        out.append(text[position : span.start])
        out.append(span.replacement)
        position = span.end
    out.append(text[position:])
    return "".join(out)


def _secret_spans(text: str) -> list[Span]:
    spans = [_value_span(m, "[password removed]") for m in PASSWORD.finditer(text)]
    spans += [Span(m.start(), m.end(), "[secret removed]") for m in KNOWN_KEYS.finditer(text)]
    spans += [_value_span(m, "[secret removed]") for m in LABELLED_SECRET.finditer(text)]
    spans += [_value_span(m, "[code removed]") for m in LABELLED_CODE.finditer(text)]
    not_keywords = [m.span() for m in NOT_CODE_KEYWORDS.finditer(text)]
    keyword_positions = [
        m.start()
        for m in CODE_KEYWORDS.finditer(text)
        if not any(start <= m.start() < end for start, end in not_keywords)
    ]
    for m in CODE.finditer(text):
        if any(
            m.start() - CODE_KEYWORD_DISTANCE <= k <= m.end() + CODE_KEYWORD_DISTANCE
            for k in keyword_positions
        ):
            spans.append(Span(m.start(), m.end(), "[code removed]"))
    return spans


def _value_span(match: re.Match, replacement: str) -> Span:
    return Span(match.start("value"), match.end("value"), replacement)


def _link_spans(text: str, automated: bool, auth_email: bool, auth_wording: bool) -> list[Span]:
    spans = []
    for start, end in urls.find_urls(text):
        url = text[start:end]
        try:
            strip = (
                (automated and auth_email)
                or urls.has_sensitive_param(url)
                or (automated and urls.has_token(url, STRICT_TOKEN_LENGTH))
                or (
                    (auth_wording or urls.mentions_auth(url))
                    and urls.has_token(url, LENIENT_TOKEN_LENGTH)
                )
            )
            replacement = f"[link removed: {urls.host(url)}]"
        except ValueError:
            strip, replacement = True, "[link removed]"
        if strip:
            spans.append(Span(start, end, replacement))
    return spans


def _merge(spans: list[Span]) -> list[Span]:
    merged: list[Span] = []
    for span in sorted(spans, key=lambda s: (s.start, -s.end)):
        if merged and span.start < merged[-1].end:
            last = merged[-1]
            if span.end > last.end:
                merged[-1] = Span(last.start, span.end, "[removed]")
        else:
            merged.append(span)
    return merged
