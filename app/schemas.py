"""Structured output schema for a session summary.

The LLM must fill this schema through a tool call. Every claim carries the
transcript line numbers it is based on, so a deterministic checker can verify it.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RiskCategory = Literal[
    "suicidal_ideation", "self_harm", "harm_to_others", "abuse", "substance_use"
]
RiskStatus = Literal["endorsed", "denied", "unclear"]
Severity = Literal["low", "moderate", "high"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Claim(_Strict):
    text: str = Field(..., min_length=3, max_length=400,
                      description="One short factual statement, in neutral clinical language.")
    citations: list[int] = Field(default_factory=list,
                                 description="Transcript line numbers (the N in 'LN') that support the claim.")


class ActionItem(_Strict):
    description: str = Field(..., min_length=3, max_length=300)
    owner: Literal["client", "therapist", "both"]
    due: str = Field("before next session", max_length=80,
                     description="When it is due, e.g. 'daily', 'by Friday', 'before next session'.")
    citations: list[int] = Field(default_factory=list)


class RiskFlag(_Strict):
    category: RiskCategory
    status: RiskStatus = Field("endorsed", description="endorsed = present; denied = client denied when screened; unclear = asked but answer unclear.")
    severity: Severity = "moderate"
    evidence: str = Field(..., max_length=400, description="Short quote or paraphrase of what was said.")
    citations: list[int] = Field(default_factory=list)


class SessionSummary(_Strict):
    presenting_concerns: list[Claim] = Field(default_factory=list,
                                             description="What the client says is troubling them.")
    observations: list[Claim] = Field(default_factory=list,
                                      description="Therapist observations: affect, behaviour, scores.")
    key_themes: list[Claim] = Field(default_factory=list)
    interventions: list[Claim] = Field(default_factory=list,
                                       description="Techniques the therapist used in this session.")
    risk_flags: list[RiskFlag] = Field(default_factory=list,
                                       description="ANY mention of self-harm, suicidal thoughts, harm to others, abuse or substance use, including denials. Never omit.")
    action_items: list[ActionItem] = Field(default_factory=list,
                                           description="Homework and follow-ups, with owner and due date.")
    next_session_plan: list[Claim] = Field(default_factory=list)


CLAIM_SECTIONS = ("presenting_concerns", "observations", "key_themes",
                  "interventions", "next_session_plan")
