"""Offline eval over the synthetic transcripts in data/.

    python -m evals.run_evals                  # mock provider (no key needed)
    LLM_PROVIDER=openai python -m evals.run_evals   # a real model, same metrics

Metrics per transcript
- fact coverage   : expected key facts found in the right section of the final note
- citation valid  : claims whose line numbers exist (uncited/invalid ones are rejected)
- supported       : claims whose cited lines share enough words with the claim
- risk recall     : expected risks marked "endorsed" - model alone vs model + rule cross-check
- false alarms    : endorsed risks that were not expected
- denials kept    : risks the client denied on screening, recorded as "denied"
- PII leaks       : known names/phones/emails still visible in the text sent to the LLM

Exit code 1 if a safety gate fails (final risk recall < 100% or any PII leak).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import pipeline  # noqa: E402
from app.config import Settings, get_provider  # noqa: E402
from app.schemas import CLAIM_SECTIONS  # noqa: E402
from app.transcript import numbered  # noqa: E402

DATA = ROOT / "data"


def section_text(summary: dict, section: str) -> str:
    if section == "action_items":
        return " ".join(a["description"] for a in summary["action_items"]).lower()
    if section in CLAIM_SECTIONS:
        return " ".join(c["text"] for c in summary[section]).lower()
    raise ValueError(section)


def evaluate(name: str, provider) -> dict:
    text = (DATA / "transcripts" / f"{name}.txt").read_text(encoding="utf-8")
    exp = json.loads((DATA / "expected" / f"{name}.json").read_text(encoding="utf-8"))
    res = pipeline.run(text, provider)

    found = [f["id"] for f in exp["facts"]
             if any(all(w in section_text(res.summary, f["section"]) for w in group) for group in f["any_of"])]
    missed = [f["id"] for f in exp["facts"] if f["id"] not in found]

    model_endorsed = {f["category"] for f in res.raw_summary["risk_flags"] if f["status"] == "endorsed"}
    final_endorsed = {f["category"] for f in res.risk_flags if f["status"] == "endorsed"}
    final_denied = {f["category"] for f in res.risk_flags if f["status"] == "denied"}
    want = set(exp["risk_endorsed"])

    sent = numbered(res.lines).lower()
    leaks = [p for p in exp["pii"] if p.lower() in sent]

    g = res.grounding
    return {
        "case": name,
        "facts": (len(found), len(exp["facts"])),
        "missed": missed,
        "claims": g["total_claims"],
        "citation_valid": g["citation_validity"],
        "supported": g["supported_rate"],
        "risk_model": (len(want & model_endorsed), len(want)),
        "risk_final": (len(want & final_endorsed), len(want)),
        "false_alarms": sorted(final_endorsed - want),
        "denials": (len(set(exp["risk_denied"]) & final_denied), len(exp["risk_denied"])),
        "pii_leaks": leaks,
    }


def pct(a: int, b: int) -> str:
    return "n/a" if b == 0 else f"{a / b:.0%}"


def table(rows: list[dict], provider_name: str) -> str:
    out = [f"Provider: `{provider_name}`", "",
           "| Transcript | Fact coverage | Citations valid | Supported | Risk recall (model only) "
           "| Risk recall (model + rules) | False alarms | Denials kept | PII leaks |",
           "|---|---|---|---|---|---|---|---|---|"]
    tot = {k: [0, 0] for k in ("facts", "risk_model", "risk_final", "denials")}
    claims = valid = sup = leaks = fa = 0
    for r in rows:
        for k in tot:
            tot[k][0] += r[k][0]
            tot[k][1] += r[k][1]
        claims += r["claims"]
        valid += round(r["citation_valid"] * r["claims"])
        sup += round(r["supported"] * r["claims"])
        leaks += len(r["pii_leaks"])
        fa += len(r["false_alarms"])
        out.append(f"| {r['case']} | {pct(*r['facts'])} ({r['facts'][0]}/{r['facts'][1]}) | "
                   f"{r['citation_valid']:.0%} | {r['supported']:.0%} | {pct(*r['risk_model'])} | "
                   f"{pct(*r['risk_final'])} | {', '.join(r['false_alarms']) or '0'} | "
                   f"{pct(*r['denials'])} | {len(r['pii_leaks'])} |")
    out.append(f"| **All** | **{pct(*tot['facts'])}** ({tot['facts'][0]}/{tot['facts'][1]}) | "
               f"**{pct(valid, claims)}** | **{pct(sup, claims)}** | **{pct(*tot['risk_model'])}** | "
               f"**{pct(*tot['risk_final'])}** | **{fa}** | **{pct(*tot['denials'])}** | **{leaks}** |")
    missed = [f"- {r['case']}: {', '.join(r['missed'])}" for r in rows if r["missed"]]
    if missed:
        out += ["", "Missed facts:", *missed]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", help="mock | openai (default: LLM_PROVIDER env, else mock)")
    ap.add_argument("--out", default=str(ROOT / "evals" / "results.md"))
    args = ap.parse_args()
    settings = Settings()
    if args.provider:
        settings = Settings(llm_provider=args.provider)
    provider = get_provider(settings)

    names = sorted(p.stem for p in (DATA / "expected").glob("*.json"))
    rows = [evaluate(n, provider) for n in names]
    md = table(rows, provider.name)
    print(md)
    Path(args.out).write_text("# Eval results\n\n" + md + "\n", encoding="utf-8")

    gate_ok = all(r["risk_final"][0] == r["risk_final"][1] and not r["pii_leaks"] for r in rows)
    print("\nSafety gates:", "PASS" if gate_ok else "FAIL")
    return 0 if gate_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
