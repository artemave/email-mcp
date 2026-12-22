from dataclasses import dataclass
from typing import Protocol

from email_gateway.classifier import Review
from email_gateway.normalize import body_text, normalize_text
from email_gateway.rules import Analysis, Decision, analyse, redact
from email_gateway.senders import is_automated


class Reviewer(Protocol):
    def review(self, subject: str, body: str) -> Review: ...


@dataclass(frozen=True)
class EmailText:
    """The parts of an email that are classified and, if allowed, published."""

    subject: str
    body: str
    automated: bool

    @classmethod
    def from_jmap(cls, email: dict) -> "EmailText":
        return cls(
            subject=normalize_text(email["subject"] or ""),
            body=body_text(email),
            automated=is_automated(email),
        )


@dataclass(frozen=True)
class Outcome:
    analysis: Analysis
    subject: str | None
    body: str | None
    review: Review | None = None

    @property
    def published(self) -> bool:
        return self.subject is not None

    @property
    def quarantine(self) -> list[str]:
        return self.analysis.quarantine + (self.review.quarantine if self.review else [])

    @property
    def replacements(self) -> list[str]:
        spans = self.analysis.subject + self.analysis.body
        if self.review:
            spans += self.review.subject + self.review.body
        return [s.replacement for s in spans]

    @property
    def decision(self) -> Decision:
        if not self.published:
            return "QUARANTINE"
        return "REDACT" if self.replacements else "SAFE"


def apply_rules(text: EmailText) -> Outcome:
    analysis = analyse(text.subject, text.body, text.automated)
    if analysis.decision == "QUARANTINE":
        return Outcome(analysis, None, None)
    return Outcome(
        analysis, redact(text.subject, analysis.subject), redact(text.body, analysis.body)
    )


def apply_classifier(outcome: Outcome, classifier: Reviewer) -> Outcome:
    """Reviews what the rules would publish. The classifier can only remove more."""
    if not outcome.published:
        return outcome
    review = classifier.review(outcome.subject, outcome.body)
    if review.quarantine:
        return Outcome(outcome.analysis, None, None, review)
    return Outcome(
        outcome.analysis,
        redact(outcome.subject, review.subject),
        redact(outcome.body, review.body),
        review,
    )
