"""Render the checked summary as a SOAP-style progress note (Markdown)."""
from __future__ import annotations

LABEL = {"suicidal_ideation": "Suicidal ideation", "self_harm": "Self-harm",
         "harm_to_others": "Harm to others", "abuse": "Abuse / safety at home",
         "substance_use": "Substance use"}


def _cite(nums: list[int]) -> str:
    return " (" + ", ".join(f"L{n}" for n in nums) + ")" if nums else " (uncited)"


def _items(claims: list[dict], empty: str = "None recorded.") -> list[str]:
    if not claims:
        return [f"- {empty}"]
    return [f"- {c['text']}{_cite(c['citations'])}" + (" [needs review]" if c.get("needs_review") else "")
            for c in claims]


def soap_markdown(summary: dict, risk_flags: list[dict]) -> str:
    out: list[str] = ["# Session note (draft for clinician review)", ""]
    active = [f for f in risk_flags if f["status"] != "denied"]
    if active:
        out += ["> **RISK ALERT - review before signing this note.**"]
        for f in active:
            out.append(f"> - **{LABEL[f['category']]}** ({f['status']}, {f['severity']} severity): "
                       f"\"{f['evidence']}\"{_cite(f['citations'])}")
        out.append("")

    out += ["## S - Subjective", "**Presenting concerns**", *_items(summary["presenting_concerns"]), ""]
    out += ["## O - Objective", "**Observations**", *_items(summary["observations"]),
            "", "**Interventions used**", *_items(summary["interventions"]), ""]
    out += ["## A - Assessment", "**Key themes**", *_items(summary["key_themes"]), "", "**Risk screening**"]
    if risk_flags:
        for f in risk_flags:
            src = "+".join(f["sources"])
            sev = "" if f["status"] == "denied" else f"{f['severity']}; "
            out.append(f"- {LABEL[f['category']]}: {f['status']} ({sev}source: {src})"
                       f"{_cite(f['citations'])}" + (" [needs review]" if f.get("needs_review") else ""))
    else:
        out.append("- No risk indicators mentioned in the transcript. Not screened in this session.")
    out += ["", "## P - Plan", "**Follow-up actions**"]
    if summary["action_items"]:
        for a in summary["action_items"]:
            out.append(f"- [ ] {a['description']} - owner: {a['owner']}, due: {a['due']}{_cite(a['citations'])}"
                       + (" [needs review]" if a.get("needs_review") else ""))
    else:
        out.append("- None recorded.")
    out += ["", "**Next session**", *_items(summary["next_session_plan"]), "",
            "_AI-generated draft from a de-identified transcript. Every line cites the transcript. "
            "The clinician is responsible for the final note._"]
    return "\n".join(out)
