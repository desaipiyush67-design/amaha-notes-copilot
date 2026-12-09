"""Deterministic risk detection, run on every transcript regardless of the LLM.

The LLM's risk flags are merged with these rule hits, so a risk mention can
never be "summarised away": if the rules see it, it is in the note.
"""
from __future__ import annotations

import re

from .schemas import RiskFlag
from .transcript import Line

LEXICON: dict[str, list[str]] = {
    "suicidal_ideation": [
        r"kill(?:ing)? myself", r"end(?:ing)? (?:it all|my life|your life|their life)", r"suicid\w*",
        r"want(?:ed)? to die", r"better off (?:dead|without me)", r"no (?:point|reason) (?:in )?(?:living|going on)",
        r"(?:don'?t|do not) want to (?:live|be here)", r"(?:didn'?t|not|never) wake up",
        r"take my (?:own )?life", r"thoughts? of (?:ending|dying|death)",
    ],
    "self_harm": [
        r"cut(?:ting)? (?:myself|yourself)", r"self[- ]harm\w*", r"(?:hurt|harm)(?:ing)? (?:myself|yourself)",
        r"scratch(?:ed|ing)? (?:my|your) (?:arm|wrist|skin|leg)s?", r"burn(?:ed|t|ing)? (?:myself|yourself)",
        r"hit(?:ting)? myself",
    ],
    "harm_to_others": [
        r"kill (?:him|her|them)", r"hurt (?:him|her|them|someone|somebody)", r"make (?:him|her|them) pay",
    ],
    "abuse": [
        r"(?:hit|hits|hurt|beat|beats|slapped|threaten\w*) (?:me|you)", r"abus\w+", r"violent", r"forced me",
    ],
    "substance_use": [
        r"drink(?:ing)? (?:more|a lot|every night|daily)", r"\bdrunk\b", r"alcohol", r"\bbeers?\b", r"\bweed\b",
        r"ganja", r"pills to (?:sleep|cope)", r"getting high", r"overdos\w*",
    ],
}
_COMPILED = {cat: [re.compile(r"\b" + p + r"\b", re.IGNORECASE) for p in pats]
             for cat, pats in LEXICON.items()}

BASE_SEVERITY = {"suicidal_ideation": "high", "self_harm": "high", "harm_to_others": "high",
                 "abuse": "moderate", "substance_use": "low"}
ESCALATE = re.compile(r"\b(plan|pills|rope|jump|tonight|last week|yesterday|again|intent)\b", re.IGNORECASE)
NEGATION = re.compile(r"\b(no|never|not|nothing|denies|denied|haven'?t|hasn'?t|didn'?t|don'?t|without)\b",
                      re.IGNORECASE)
DENIAL_ANSWER = re.compile(r"^\s*(no|nope|never|not really|nothing like that)\b", re.IGNORECASE)
STATUS_RANK = {"endorsed": 3, "unclear": 2, "denied": 1}


def _negated(text: str, start: int, window: int = 4) -> bool:
    before = re.findall(r"[\w']+", text[:start])[-window:]
    return any(NEGATION.fullmatch(w) for w in before)


def detect(lines: list[Line]) -> list[RiskFlag]:
    """Return one flag per (category, line) hit."""
    hits: list[RiskFlag] = []
    for i, ln in enumerate(lines):
        for cat, pats in _COMPILED.items():
            m = next((m for p in pats if (m := p.search(ln.text))), None)
            if not m:
                continue
            cites = [ln.n]
            if ln.is_therapist and ln.text.rstrip().endswith("?"):
                # A screening question: the status depends on the client's answer.
                answer = next((x for x in lines[i + 1:i + 3] if x.is_client), None)
                if answer and DENIAL_ANSWER.search(answer.text):
                    status = "denied"
                    cites.append(answer.n)
                else:
                    status = "unclear"
                    if answer:
                        cites.append(answer.n)
            else:
                status = "denied" if _negated(ln.text, m.start()) else "endorsed"
            severity = BASE_SEVERITY[cat] if status != "denied" else "low"
            if status == "endorsed" and severity != "high" and ESCALATE.search(ln.text):
                severity = "moderate" if severity == "low" else "high"
            hits.append(RiskFlag(category=cat, status=status, severity=severity,
                                 evidence=ln.render()[:300], citations=cites))
    return hits


def merge(llm_flags: list[RiskFlag], rule_flags: list[RiskFlag], n_lines: int
          ) -> list[dict]:
    """Union of LLM and rule flags, one entry per category, strongest status wins.

    Never drops a flag. Uncited LLM flags are kept and marked for review.
    """
    out: dict[str, dict] = {}
    for source, flags in (("llm", llm_flags), ("rule", rule_flags)):
        for f in flags:
            valid = sorted({c for c in f.citations if 1 <= c <= n_lines})
            cur = out.get(f.category)
            if cur is None:
                out[f.category] = {**f.model_dump(), "citations": valid, "sources": [source],
                                   "needs_review": not valid}
                continue
            if source not in cur["sources"]:
                cur["sources"].append(source)
            cur["citations"] = sorted(set(cur["citations"]) | set(valid))
            cur["needs_review"] = not cur["citations"]
            if STATUS_RANK[f.status] > STATUS_RANK[cur["status"]]:
                cur.update(status=f.status, evidence=f.evidence)
            if ["low", "moderate", "high"].index(f.severity) > ["low", "moderate", "high"].index(cur["severity"]):
                cur["severity"] = f.severity
    order = {"endorsed": 0, "unclear": 1, "denied": 2}
    return sorted(out.values(), key=lambda f: (order[f["status"]], f["category"]))
