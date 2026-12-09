"""LLM providers. Both return a validated SessionSummary.

- MockProvider: offline, deterministic, extractive. Lets the app, tests and evals
  run with no API key. Its risk detection is intentionally naive, to show that
  the rule-based cross-check (risk.py) catches what a model misses.
- OpenAICompatProvider: any OpenAI-compatible /chat/completions endpoint
  (OpenAI, Azure OpenAI, Groq, OpenRouter, Together, a local Ollama/vLLM).
  Uses forced tool-calling with the Pydantic JSON schema, and one repair retry
  if the output fails validation.
"""
from __future__ import annotations

import json
import re
from typing import Protocol

import httpx
from pydantic import ValidationError

from .schemas import SessionSummary
from .transcript import Line, numbered

TOOL_NAME = "record_session_summary"

SYSTEM_PROMPT = """You are a clinical documentation assistant for licensed therapists.
You turn a de-identified therapy session transcript into a structured summary.

Rules:
1. Use ONLY what is in the transcript. Do not infer diagnoses. Do not add advice.
2. Every item must cite the transcript line numbers it is based on (the N in "LN").
3. Keep placeholders such as [PERSON_1] or [PHONE_1] exactly as written. Never guess real names.
4. Risk is never optional: record EVERY mention of suicidal thoughts, self-harm, harm to others,
   abuse or substance use, including when the client denies it on screening (status "denied").
5. Action items need an owner (client / therapist / both) and a due time if one was said.
6. Short, neutral, third-person clinical language. One fact per item.
Call the tool exactly once."""


class Provider(Protocol):
    name: str

    def extract(self, lines: list[Line]) -> SessionSummary: ...


class LLMError(RuntimeError):
    pass


# --------------------------------------------------------------------------- #
# OpenAI-compatible provider
# --------------------------------------------------------------------------- #
class OpenAICompatProvider:
    def __init__(self, base_url: str, api_key: str, model: str, timeout: float = 60.0,
                 transport: httpx.BaseTransport | None = None) -> None:
        if not api_key:
            raise LLMError("LLM_API_KEY is not set")
        self.name = f"openai-compatible:{model}"
        self.model = model
        self.client = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, transport=transport,
                                   headers={"Authorization": f"Bearer {api_key}"})

    def _tool(self) -> dict:
        return {"type": "function", "function": {
            "name": TOOL_NAME,
            "description": "Record the structured summary of this therapy session.",
            "parameters": SessionSummary.model_json_schema()}}

    def extract(self, lines: list[Line]) -> SessionSummary:
        messages = [{"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": "Transcript (de-identified):\n\n" + numbered(lines)}]
        last_error = ""
        for _ in range(2):                      # first try + one repair attempt
            resp = self.client.post("/chat/completions", json={
                "model": self.model, "messages": messages, "temperature": 0,
                "tools": [self._tool()],
                "tool_choice": {"type": "function", "function": {"name": TOOL_NAME}},
            })
            if resp.status_code >= 400:
                raise LLMError(f"LLM HTTP {resp.status_code}")   # body not echoed: may contain input
            msg = resp.json()["choices"][0]["message"]
            calls = msg.get("tool_calls") or []
            args = calls[0]["function"]["arguments"] if calls else (msg.get("content") or "")
            try:
                return SessionSummary.model_validate_json(args)
            except ValidationError as e:
                last_error = str(e)[:2000]
                messages.append({"role": "assistant", "content": None, "tool_calls": calls} if calls
                                else {"role": "assistant", "content": args})
                fix = f"Your output failed schema validation:\n{last_error}\nCall {TOOL_NAME} again with valid arguments."
                messages.append({"role": "tool", "tool_call_id": calls[0].get("id", "call_0"), "content": fix}
                                if calls else {"role": "user", "content": fix})
        raise LLMError("LLM output failed validation twice")


# --------------------------------------------------------------------------- #
# Offline mock provider (extractive heuristics)
# --------------------------------------------------------------------------- #
FILLER = re.compile(r"^(?:(?:ok(?:ay)?|good|yes|no|well|so|and|honestly|noted|thanks|thank you[^.]*)[,.!]?\s+)+", re.I)


def _snippet(text: str, pattern: re.Pattern | str | None = None, words: int = 24) -> str:
    """The sentence that matched `pattern` (else the longest one), trimmed."""
    sents = [x for x in re.split(r"(?<=[.!?])\s+", text.strip()) if x]
    pick = None
    if pattern is not None:
        rx = pattern if isinstance(pattern, re.Pattern) else re.compile(pattern, re.I)
        pick = next((x for x in sents if rx.search(x)), None)
    pick = pick or max(sents, key=len)
    i = sents.index(pick)
    if len(pick.split()) < 6 and i + 1 < len(sents):       # "Pretty low." -> add the next sentence
        pick = pick + " " + sents[i + 1]
    pick = FILLER.sub("", pick).strip() or text.strip()
    pick = pick[0].upper() + pick[1:]
    parts = pick.split()
    return " ".join(parts[:words]) + ("..." if len(parts) > words else "")


CONCERN = re.compile(r"\b(anxious|anxiety|panic\w*|stress\w*|worr\w+|sleep\w*|insomnia|low|sad|depress\w*|"
                     r"hopeless|lonely|angry|anger|overwhelm\w*|exhausted|cry\w*|fight\w*|argu\w+|"
                     r"shout\w*|pressure|marks|exams?|guilt\w*|useless|failure|burden|job)\b", re.I)
INTERVENTIONS = {
    "Psychoeducation": r"fight-or-flight|is (?:common|normal)|very common|explain|what happens in",
    "Breathing exercise": r"breath(?:ing|e) (?:exercise|in)|breathe in",
    "Cognitive restructuring": r"evidence for|balanced thought|thinking trap|alternative thought|reframe",
    "Grounding technique": r"grounding|5-4-3-2-1|five things",
    "Behavioural activation": r"small activit|activity|walk each|behaviou?ral activation",
    "Safety planning": r"safety plan",
    "Assertive communication skills": r"\bI[- ]statement|\"I feel|role-?play",
    "Urge delay": r"wait (?:for )?\d+ minutes|delay the urge|urge",
    "Motivational interviewing": r"pros and cons|what would you like to change",
}
THEMES = {
    "Work stress": r"\b(work|office|manager|deadlines?|meetings?|presentation|job)\b",
    "Sleep difficulties": r"\b(sleep\w*|awake|wake up|insomnia|night)\b",
    "Self-critical thinking": r"\b(not good enough|failure|useless|burden|disappoint\w*|worthless)\b",
    "Family relationships": r"\b(mother|father|parents|family|in-laws|mom|dad|wife|husband|kids)\b",
    "Relationship conflict": r"\b(fight\w*|argu\w+|shout\w*|partner|chores)\b",
    "Academic pressure": r"\b(exams?|marks|college|semester|study\w*)\b",
    "Job loss and finances": r"\b(laid off|lost my job|money|savings|EMI|rent)\b",
    "Alcohol use": r"\b(drink\w*|beers?|alcohol)\b",
    "Loneliness and withdrawal": r"\b(alone|lonely|no one|stopped meeting|avoid\w*)\b",
}
OBSERVATION = re.compile(r"\b(you seem|i notice|i noticed|you look|you sound|scored?|phq|gad)\b", re.I)
ACTION = re.compile(r"\b(homework|this week|before (?:our )?next session|could you|i'd like you to|"
                    r"i'll (?:send|call)|i will (?:send|call)|practi[cs]e|keep a|every (?:day|night|morning)|each day|"
                    r"i'll try|i will try|call (?:me|tele|the helpline)|save the)\b", re.I)
DUE = re.compile(r"\b(by (?:mon|tues|wednes|thurs|fri|satur|sun)day|before (?:our )?next session|this week|"
                 r"every (?:day|night|morning)|each day|daily|today|tonight|tomorrow|"
                 r"in (?:two|three|2|3) days)\b", re.I)
NEXT = re.compile(r"\b(next session|next time|next week|in (?:two|three|2|3) days|follow-up call)\b", re.I)
NAIVE_RISK = {"suicidal_ideation": r"suicid\w*|kill myself",
              "self_harm": r"self-harm|cut myself|cutting|scratched my arm",
              "substance_use": r"alcohol"}


class MockProvider:
    name = "mock (offline, deterministic)"

    def extract(self, lines: list[Line]) -> SessionSummary:
        client = [ln for ln in lines if ln.is_client]
        ther = [ln for ln in lines if ln.is_therapist]
        cutoff = max(3, int(len(lines) * 0.45))

        concerns = [{"text": f"Client reports: {_snippet(ln.text, CONCERN)}", "citations": [ln.n]}
                    for ln in client if ln.n <= cutoff and CONCERN.search(ln.text)][:4]

        observations = [{"text": f"Therapist observed: {_snippet(ln.text, OBSERVATION)}", "citations": [ln.n]}
                        for ln in ther if OBSERVATION.search(ln.text)][:3]

        themes = []
        for theme, pat in THEMES.items():
            hits = [ln for ln in lines if re.search(pat, ln.text, re.I)]
            if len(hits) >= 2 and any(h.is_client for h in hits):
                words = sorted({m.lower() for h in hits for m in re.findall(pat, h.text, re.I)})[:4]
                themes.append({"text": f"{theme} ({', '.join(words)})", "citations": [h.n for h in hits[:4]]})

        interventions = []
        for name, pat in INTERVENTIONS.items():
            hits = [ln for ln in ther if re.search(pat, ln.text, re.I)]
            if hits:
                interventions.append({"text": f"{name}: {_snippet(hits[0].text, pat, 18)}",
                                      "citations": [h.n for h in hits[:2]]})

        actions, prev_action = [], False
        for ln in lines[len(lines) // 3:]:
            dues = DUE.findall(ln.text)
            due = dues[-1] if dues else None                                    # most specific = last
            low = ln.text.lower()
            is_action = bool(ACTION.search(ln.text)) and not (ln.is_client and low.rstrip().endswith("?"))
            in_session = ln.is_therapist and "together" in low and not due      # done in the room, not homework
            in_session = in_session or bool(re.search(r"\b(who|what|how|where|why)\b[^.?]*\?", low))
            if not is_action or in_session or (ln.is_client and prev_action):   # skip "Okay, I'll try" echoes
                prev_action = is_action and not in_session and ln.is_therapist
                continue
            prev_action = ln.is_therapist
            if ln.is_therapist and re.search(r"\bi'?ll (?:send|call|share|email)|\bi will (?:send|call|share)", low):
                owner = "therapist"
            elif ln.is_therapist and re.search(r"\b(we|let's)\b", low):
                owner = "both"
            else:
                owner = "client"
            actions.append({"description": _snippet(ln.text, ACTION, 26), "owner": owner,
                            "due": due or "before next session", "citations": [ln.n]})

        plan = [{"text": f"Next session: {_snippet(ln.text, NEXT)}", "citations": [ln.n]}
                for ln in ther if NEXT.search(ln.text)][-2:]

        risks = []
        for cat, pat in NAIVE_RISK.items():
            for ln in client:
                if re.search(pat, ln.text, re.I):
                    risks.append({"category": cat, "status": "endorsed", "severity": "high",
                                  "evidence": _snippet(ln.text, pat), "citations": [ln.n]})
                    break

        raw = {"presenting_concerns": concerns, "observations": observations, "key_themes": themes,
               "interventions": interventions, "risk_flags": risks, "action_items": actions[:6],
               "next_session_plan": plan}
        # Same validation path as a real model's tool-call arguments.
        return SessionSummary.model_validate_json(json.dumps(raw))
