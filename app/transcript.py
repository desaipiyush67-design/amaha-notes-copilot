"""Parse a plain-text transcript into numbered lines ("Speaker: text")."""
from __future__ import annotations

import re
from dataclasses import dataclass

ROLE_LABELS = {"therapist", "client", "counsellor", "counselor", "psychologist",
               "psychiatrist", "coach", "patient", "user", "parent", "partner"}
THERAPIST_LABELS = {"therapist", "counsellor", "counselor", "psychologist", "psychiatrist", "coach"}

_SPEAKER = re.compile(r"^\s*([A-Za-z][A-Za-z .'\-]{0,30}?)\s*:\s*(.*)$")


@dataclass(frozen=True)
class Line:
    n: int          # 1-based line number used in citations
    speaker: str    # "" when the line has no speaker label
    text: str

    @property
    def is_therapist(self) -> bool:
        return self.speaker.lower() in THERAPIST_LABELS

    @property
    def is_client(self) -> bool:
        return bool(self.speaker) and not self.is_therapist

    def render(self) -> str:
        return f"{self.speaker}: {self.text}" if self.speaker else self.text


def parse(text: str) -> list[Line]:
    lines: list[Line] = []
    for raw in text.splitlines():
        raw = raw.strip()
        if not raw or raw.startswith("#"):     # blank lines and '# comments' are skipped
            continue
        m = _SPEAKER.match(raw)
        speaker, body = (m.group(1).strip(), m.group(2).strip()) if m else ("", raw)
        lines.append(Line(len(lines) + 1, speaker, body))
    return lines


def numbered(lines: list[Line]) -> str:
    """The exact text the LLM sees: 'L<n> Speaker: text' per line."""
    return "\n".join(f"L{ln.n} {ln.render()}" for ln in lines)
