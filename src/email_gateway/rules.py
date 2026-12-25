import re
from dataclasses import dataclass, field
from typing import Literal

from email_gateway import confusables, urls

Decision = Literal["SAFE", "REDACT", "QUARANTINE"]

CODE_KEYWORDS = re.compile(
    r"\b(?:code|passcode|pin|otp|one[- ]time|verification|verify|security|authenticat\w*|2fa"
    r"|two[- ]factor|2-step|confirmation|vérification|sécurité|usage unique|authentification"
    r"|код\w*|подтвержд\w*|проверочн\w*|одноразов\w*|парол\w*|авторизац\w*)\b",
    re.IGNORECASE,
)
NOT_CODE_KEYWORDS = re.compile(r"code postal|postal code|post ?code|zip code", re.IGNORECASE)
COMMERCE = re.compile(
    r"\b(?:orders?|commandes?|заказ\w*|parcels?|packages?|shipments?|colis|envoi|посылк\w*"
    r"|отправлени\w*|tracking|suivi|трек\w*|отслеживани\w*|pick-?up|collection|retrait"
    r"|получени\w*|delivery|livraison|доставк\w*|booking|reservation|réservation"
    r"|бронировани\w*|reference|référence|invoice|facture|tickets?|billets?|билет\w*"
    r"|appointments?|rendez-vous|заявк\w*|запис\w* на при[её]м)\b",
    re.IGNORECASE,
)
STRONG_AUTH = re.compile(
    r"verif|vérif|one[- ]?time|\botp\b|passcode|password|mot de passe|log[- ]?in|sign[- ]?in"
    r"|connexion|2fa|two[- ]factor|2-step|authenticat|authentif|подтвержд|одноразов|парол"
    r"|\bвход|авторизац|верификац",
    re.IGNORECASE,
)
COMMERCE_DISTANCE = 40
STRONG_AUTH_DISTANCE = 80
CODES = [
    # Digits may touch letters: HTML conversion can glue a code to the next sentence.
    # Digits joined to a time by a colon ("8:00-20:00") are not a code.
    re.compile(
        r"(?<![\d.,/#№-])(?<!\d:)(?:[A-Z]{1,3}-)?(?:\d{4,10}|\d{2,4}(?:[ -]\d{2,4}){1,3})(?!\d|[.,/:-]\d)"
    ),
    re.compile(
        r"(?<![\w.,/#№-])"
        r"(?:[A-Z]{1,3}-)?"
        r"(?:(?=[A-ZА-ЯЁ0-9]*\d)(?=[A-ZА-ЯЁ0-9]*[A-ZА-ЯЁ])[A-ZА-ЯЁ0-9]{4,10}"
        r"|(?=[A-ZА-ЯЁ0-9-]*\d)(?=[A-ZА-ЯЁ0-9-]*[A-ZА-ЯЁ])"
        r"[A-ZА-ЯЁ0-9]{2,5}(?:-[A-ZА-ЯЁ0-9]{2,5}){1,3})"
        r"(?!\w|[.,/-]\w)"
    ),
    re.compile(r"(?<![\w.,/#№-])(?=(?:[^\W_]*\d){3})(?=[^\W_]*[^\W\d_])[^\W_]{4,12}(?!\w|[.,/-]\w)"),
]
CODE_KEYWORD_DISTANCE = 80
LABELLED_CODE = re.compile(
    r"(?i:\b(?:code|passcode|pin|код\w*)\b(?: below)?)"
    r"(?:(?:\s+[^\W\d_]+){1,2}[*_]*\s*[:：][*_]*|[*_]*\s*(?:[:：][*_]*|(?i:\bis\b|\best\b|—|–))?)"
    r"\s*"
    r"(?P<value>(?=[\w-]*\d)[^\W_][\w-]{2,38}[^\W_]|[A-Z0-9][A-Z0-9-]{2,38}[A-Z0-9])(?![\w-])"
)

PASSWORD = re.compile(
    r"(?:password|passwd|pwd|passcode|mot de passe|mdp|пароль)"
    r"[*_]*\s*(?:[:=：]|\bis\b|\best\b|c'est|это|—|–)[*_]*\s*[«\"'“‘„]?\s*"
    r"(?P<value>[^\s<>«»\"“”]{2,63}[^\s<>«»\"“”:：])(?=[\s<>«»\"“”]|$)",
    re.IGNORECASE,
)
MIN_PROPAGATED_LENGTH = 4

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
    r"[*_]*\s*[:=][*_]*\s*[\"']?(?P<value>[\w./+=-]{12,})",
    re.IGNORECASE,
)

ALWAYS_QUARANTINE = {
    "recovery codes": re.compile(
        r"recovery codes|backup codes?|codes de récupération|codes? de secours"
        r"|резервн\w* код\w*|код(?:ы|ов|ами|ах) восстановлени\w*",
        re.IGNORECASE,
    ),
    "seed phrase": re.compile(
        r"seed phrase|recovery phrase|secret recovery|mnemonic phrase|фраз\w* восстановлени\w*",
        re.IGNORECASE,
    ),
    "private key": re.compile(r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----"),
}
# Services use "recovery code" for one-time codes; from a person it is a long-lived credential.
PERSONAL_RECOVERY_CODE = re.compile(
    r"recovery code|code de récupération|код\w* восстановлени\w*", re.IGNORECASE
)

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
    """Spans index the original subject and body; matching runs on their confusable-folded forms."""
    subject, body = confusables.fold(subject), confusables.fold(body)
    auth_email = bool(AUTH_SUBJECT.search(subject)) and (
        not COMMERCE.search(subject) or bool(STRONG_AUTH.search(subject))
    )
    auth_wording = auth_email or bool(AUTH_BODY.search(body))
    order_email = not auth_email and bool(COMMERCE.search(subject))
    subject_secrets, body_secrets = _secret_spans(subject), _secret_spans(body)
    values = {subject[s.start : s.end] for s in subject_secrets} | {
        body[s.start : s.end] for s in body_secrets
    }
    subject_spans = merge(
        subject_secrets
        + _occurrences(subject, values)
        + _link_spans(subject, automated, auth_email, auth_wording, order_email)
    )
    body_spans = merge(
        body_secrets
        + _occurrences(body, values)
        + _link_spans(body, automated, auth_email, auth_wording, order_email)
    )

    quarantine = [
        reason
        for reason, pattern in ALWAYS_QUARANTINE.items()
        if pattern.search(subject) or pattern.search(body)
    ]
    if not automated and (
        PERSONAL_RECOVERY_CODE.search(subject) or PERSONAL_RECOVERY_CODE.search(body)
    ):
        quarantine.append("recovery code")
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
    prose = _without_urls(text)
    not_keywords = [m.span() for m in NOT_CODE_KEYWORDS.finditer(prose)]
    commerce = [m.span() for m in COMMERCE.finditer(prose)]
    strong_auth = [m.span() for m in STRONG_AUTH.finditer(prose)]

    def commerce_code(start: int, end: int) -> bool:
        return _near(commerce, start, end, COMMERCE_DISTANCE) and not _near(
            strong_auth, start, end, STRONG_AUTH_DISTANCE
        )

    spans += [
        _value_span(m, "[code removed]")
        for m in LABELLED_CODE.finditer(prose)
        if not any(start <= m.start() < end for start, end in not_keywords)
        and not commerce_code(m.start("value"), m.end("value"))
    ]
    keywords = [
        m.span()
        for m in CODE_KEYWORDS.finditer(prose)
        if not any(start <= m.start() < end for start, end in not_keywords)
    ]
    for pattern in CODES:
        for m in pattern.finditer(prose):
            if _near(keywords, m.start(), m.end(), CODE_KEYWORD_DISTANCE) and not commerce_code(
                m.start(), m.end()
            ):
                spans.append(Span(m.start(), m.end(), "[code removed]"))
    return spans


def _without_urls(text: str) -> str:
    """Blanks out links, keeping offsets. Links are judged by the link rules, not the code rules."""
    return urls.URL.sub(lambda m: " " * len(m.group()), text)


def _near(matches: list[tuple[int, int]], start: int, end: int, distance: int) -> bool:
    return any(m_start <= end + distance and m_end >= start - distance for m_start, m_end in matches)


def _occurrences(text: str, values: set[str]) -> list[Span]:
    """Every copy of an already-found secret, wherever it appears (including inside links)."""
    return [
        Span(m.start(), m.end(), "[removed]")
        for value in values
        if len(value) >= MIN_PROPAGATED_LENGTH
        for m in re.finditer(re.escape(value), text)
    ]


def _value_span(match: re.Match, replacement: str) -> Span:
    return Span(match.start("value"), match.end("value"), replacement)


def _link_spans(
    text: str, automated: bool, auth_email: bool, auth_wording: bool, order_email: bool
) -> list[Span]:
    prose = _without_urls(text)
    access_wording = [m.span() for m in STRONG_AUTH.finditer(prose)] + [
        m.span() for m in AUTH_BODY.finditer(prose)
    ]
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
            order_link = order_email or (not auth_wording and urls.mentions_order(url))
            if strip and order_link:
                strip = urls.mentions_account_access(url) or _near(
                    access_wording, start, start, STRONG_AUTH_DISTANCE
                )
            replacement = f"[link removed: {urls.host(url)}]"
        except ValueError:
            strip, replacement = True, "[link removed]"
        if strip:
            spans.append(Span(start, end, replacement))
    return spans


def merge(spans: list[Span]) -> list[Span]:
    merged: list[Span] = []
    for span in sorted(spans, key=lambda s: (s.start, -s.end)):
        if merged and span.start < merged[-1].end:
            last = merged[-1]
            if span.end > last.end:
                merged[-1] = Span(last.start, span.end, "[removed]")
        else:
            merged.append(span)
    return merged
