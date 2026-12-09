"""Citation checker: every claim must point at transcript lines that support it.

- No citation, or only out-of-range line numbers  -> REJECTED (removed from the note)
- Cited lines share too few content words with the claim -> FLAGGED (kept, marked for review)

Lexical overlap is a cheap, deterministic proxy for "supported". It catches
invented facts and wrong line numbers; an LLM/NLI judge could be layered on top.
"""
from __future__ import annotations

import re

from .schemas import CLAIM_SECTIONS, SessionSummary
from .transcript import Line

SUPPORT_THRESHOLD = 0.3

STOP = set("""
a an the and or but if of to in on at for with by from as is are was were be been being it its this that
these those i you he she they we me my your his her their our them us do does did have has had not no
so very just really also about into over than then there here what when which who how all any some can
could would should will shall may might must one two more most such own same too only up down out off
again further once both each few other nor yes okay ok well like feel feels felt get got
""".split())
# Framing words a summary adds that will not appear in the transcript itself.
META = set("""
client therapist reports reported report says said states stated describes described discussed discuss
session sessions theme themes noted notes note used uses agreed agree plan planned plans review reviewed
mentions mentioned explains explained introduced practised practiced patient counsellor asks asked
""".split())


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s", "ly"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def tokens(text: str) -> set[str]:
    words = re.findall(r"\[[A-Z]+_\d+\]|[a-z0-9']+", text.lower().replace("’", "'"))
    return {_stem(w.strip("'")) for w in words
            if w not in STOP and w not in META and len(w.strip("'")) > 2}


def support_score(claim: str, cited: list[str]) -> float:
    ct = tokens(claim)
    if not ct:
        return 0.0
    src = set().union(*(tokens(t) for t in cited)) if cited else set()
    return len(ct & src) / len(ct)


def check(summary: SessionSummary, lines: list[Line]) -> tuple[dict, dict]:
    """Return (summary dict with rejected claims removed, report)."""
    by_n = {ln.n: ln.render() for ln in lines}
    report = {"rejected": [], "flagged": [], "total_claims": 0, "valid_claims": 0}
    data = summary.model_dump()

    def judge(section: str, item: dict, text: str) -> bool:
        report["total_claims"] += 1
        cites = item.get("citations") or []
        valid = [c for c in cites if c in by_n]
        if not cites or len(valid) != len(cites):
            reason = "no citation" if not cites else f"invalid line numbers {sorted(set(cites) - set(valid))}"
            report["rejected"].append({"section": section, "text": text, "reason": reason})
            return False
        score = support_score(text, [by_n[c] for c in valid])
        item["support"] = round(score, 2)
        if score < SUPPORT_THRESHOLD:
            item["needs_review"] = True
            report["flagged"].append({"section": section, "text": text, "citations": valid,
                                      "reason": f"weak support ({score:.0%} word overlap)"})
        report["valid_claims"] += 1
        return True

    for section in CLAIM_SECTIONS:
        data[section] = [c for c in data[section] if judge(section, c, c["text"])]
    data["action_items"] = [a for a in data["action_items"]
                            if judge("action_items", a, a["description"])]
    # Risk flags are NOT filtered here: risk.merge() keeps every one of them.
    report["citation_validity"] = (report["valid_claims"] / report["total_claims"]
                                   if report["total_claims"] else 1.0)
    supported = report["valid_claims"] - len(report["flagged"])
    report["supported_rate"] = supported / report["total_claims"] if report["total_claims"] else 1.0
    return data, report
