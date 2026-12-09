"""transcript -> redact -> LLM extraction -> grounding check -> risk cross-check -> SOAP note."""
from __future__ import annotations

from dataclasses import dataclass

from . import grounding, risk
from .llm import Provider
from .redact import Redactor
from .render import soap_markdown
from .transcript import Line, parse


class InputError(ValueError):
    pass


@dataclass
class NoteResult:
    lines: list[Line]              # redacted, numbered
    raw_summary: dict              # what the model returned (validated)
    summary: dict                  # after the grounding check
    grounding: dict
    risk_flags: list[dict]
    rule_flags: list[dict]
    note_markdown: str
    redactor: Redactor             # holds the reverse map: server-side only
    provider: str

    def public(self) -> dict:
        """API response. Never includes the reverse PII map or the original text."""
        return {
            "provider": self.provider,
            "redacted_transcript": [{"n": ln.n, "speaker": ln.speaker, "text": ln.text} for ln in self.lines],
            "pii_redacted": self.redactor.counts,
            "summary": self.summary,
            "risk_flags": self.risk_flags,
            "review": {"rejected": self.grounding["rejected"], "flagged": self.grounding["flagged"]},
            "metrics": {k: self.grounding[k] for k in
                        ("total_claims", "valid_claims", "citation_validity", "supported_rate")},
            "note_markdown": self.note_markdown,
        }


def run(transcript: str, provider: Provider, known_names: list[str] | None = None,
        max_chars: int = 40000) -> NoteResult:
    if not transcript or not transcript.strip():
        raise InputError("Transcript is empty.")
    if len(transcript) > max_chars:
        raise InputError(f"Transcript is too long (max {max_chars} characters).")
    lines = parse(transcript)
    if len(lines) < 3:
        raise InputError("Transcript needs at least 3 lines.")

    red = Redactor()
    safe_lines = red.redact_lines(lines, known_names)        # only these reach the LLM
    summary = provider.extract(safe_lines)
    checked, report = grounding.check(summary, safe_lines)
    rule_hits = risk.detect(safe_lines)
    flags = risk.merge(summary.risk_flags, rule_hits, len(safe_lines))
    return NoteResult(
        lines=safe_lines, raw_summary=summary.model_dump(), summary=checked, grounding=report,
        risk_flags=flags, rule_flags=[f.model_dump() for f in rule_hits],
        note_markdown=soap_markdown(checked, flags), redactor=red, provider=provider.name,
    )
