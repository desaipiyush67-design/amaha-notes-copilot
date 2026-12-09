"""PII redaction before anything leaves the server.

Names, emails, phone numbers and long ID numbers are replaced with stable
placeholders such as [PERSON_1]. The reverse map stays in server memory only;
it is never sent to the LLM or returned by the API.

This is a rule-based redactor (regex + context patterns + a small name list).
It is deliberately conservative; a production system would add an NER model
(e.g. Microsoft Presidio) on top. Users can also pass names they know.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import replace

from .transcript import ROLE_LABELS, Line

EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
PHONE = re.compile(
    r"(?<!\w)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\w)"       # Indian mobile
    r"|(?<!\w)\(?\d{3}\)?[\s-]\d{3}[\s-]\d{4}(?!\w)"              # 123-456-7890
)
LONG_ID = re.compile(r"(?<!\w)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\w)")  # Aadhaar-like

_NAME = r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)"
RELATIONS = ("sister|brother|mother|mom|mum|father|dad|husband|wife|partner|friend|"
             "boyfriend|girlfriend|boss|manager|roommate|son|daughter|colleague|cousin|"
             "uncle|aunt|teacher|professor|neighbour|neighbor|fiance|fiancee")
CONTEXT_PATTERNS = [
    re.compile(r"\b(?:Dr|Mr|Mrs|Ms|Miss|Prof)\.?\s+" + _NAME),
    re.compile(r"\bmy (?:" + RELATIONS + r")\s+" + _NAME),
    re.compile(r"\b(?:[Mm]y name is|[Cc]alled|[Nn]amed|[Tt]his is)\s+" + _NAME),
    re.compile(r"^(?:Hi|Hello|Hey|Thanks|Thank you),?\s+" + _NAME),
]
# Small list of common first names / surnames (demo scope; see module docstring).
NAME_LIST = set("""
Aarav Aditi Aditya Akash Amit Ananya Anil Anjali Ankit Arjun Asha Ayesha Deepa Deepak
Divya Farhan Gaurav Harsh Isha Ishaan Kabir Karan Kavya Kiran Krishna Lakshmi Manoj Meera
Mohan Neha Nikhil Nisha Pooja Pranav Priya Rahul Raj Rajesh Ravi Riya Rohan Rohit Sahil
Sana Sanjay Sara Shreya Simran Sneha Sunita Suresh Tanvi Varun Vikram Vivek Zara
Sharma Mehta Iyer Reddy Nair Patel Gupta Singh Rao Kumar Das Joshi Kulkarni Menon Khan
""".split())
NOT_NAMES = {"I", "The", "Yes", "No", "Okay", "Ok", "So", "And", "But", "Not", "Good",
             "Sure", "Thanks", "Well", "Today", "Monday", "Tuesday", "Wednesday", "Thursday",
             "Friday", "Saturday", "Sunday", "Welcome", "Honestly", "Maybe", "Everyone"}


class Redactor:
    def __init__(self) -> None:
        self._forward: dict[tuple[str, str], str] = {}
        self.reverse: dict[str, str] = {}          # placeholder -> original (server only)
        self._count: dict[str, int] = defaultdict(int)

    def _placeholder(self, kind: str, original: str) -> str:
        key = (kind, original.lower())
        if key not in self._forward:
            self._count[kind] += 1
            ph = f"[{kind}_{self._count[kind]}]"
            self._forward[key] = ph
            self.reverse[ph] = original
        return self._forward[key]

    @property
    def counts(self) -> dict[str, int]:
        return dict(self._count)

    # -- names ---------------------------------------------------------------
    def _collect_names(self, lines: list[Line], known: list[str]) -> list[str]:
        found: set[str] = {k.strip() for k in known if k and k.strip()}
        for ln in lines:
            if ln.speaker and ln.speaker.lower() not in ROLE_LABELS:
                found.add(ln.speaker)
            for pat in CONTEXT_PATTERNS:
                for m in pat.finditer(ln.text):
                    found.add(m.group(1))
            for tok in re.findall(r"\b[A-Z][a-z]+\b", ln.text):
                if tok in NAME_LIST:
                    found.add(tok)
        names = {n for n in found if n not in NOT_NAMES}
        # Longest first so "Arjun Mehta" wins over "Arjun".
        return sorted(names, key=len, reverse=True)

    def _register_names(self, names: list[str]) -> list[tuple[re.Pattern, str]]:
        surfaces: dict[str, str] = {}
        for name in names:                            # longest first
            ph = self._forward.get(("PERSON", name.lower())) or self._placeholder("PERSON", name)
            surfaces[name.lower()] = ph
            for part in name.split():                 # "Arjun" alone = same person
                if part not in NOT_NAMES:
                    surfaces.setdefault(part.lower(), ph)
                    self._forward.setdefault(("PERSON", part.lower()), ph)
        return [(re.compile(r"\b" + re.escape(s) + r"\b", re.IGNORECASE), ph)
                for s, ph in sorted(surfaces.items(), key=lambda kv: len(kv[0]), reverse=True)]

    # -- main ----------------------------------------------------------------
    def redact_text(self, text: str, name_rules: list[tuple[re.Pattern, str]]) -> str:
        text = EMAIL.sub(lambda m: self._placeholder("EMAIL", m.group(0)), text)
        text = LONG_ID.sub(lambda m: self._placeholder("ID", m.group(0)), text)
        text = PHONE.sub(lambda m: self._placeholder("PHONE", m.group(0)), text)
        for pat, ph in name_rules:
            text = pat.sub(ph, text)
        return text

    def redact_lines(self, lines: list[Line], known_names: list[str] | None = None) -> list[Line]:
        rules = self._register_names(self._collect_names(lines, known_names or []))
        out = []
        for ln in lines:
            speaker = ln.speaker
            if speaker and speaker.lower() not in ROLE_LABELS:
                speaker = self.redact_text(speaker, rules)
            out.append(replace(ln, speaker=speaker, text=self.redact_text(ln.text, rules)))
        return out

    def reidentify(self, text: str) -> str:
        return re.sub(r"\[(?:PERSON|EMAIL|PHONE|ID)_\d+\]",
                      lambda m: self.reverse.get(m.group(0), m.group(0)), text)
