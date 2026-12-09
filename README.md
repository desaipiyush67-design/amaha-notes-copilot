# Notes Copilot

Turn a therapy session transcript into a clean, **cited** SOAP note with follow-up actions, in a way that is
**safe by default**: personal details are removed before any model call, every line of the note points back to
the transcript, and risk (self-harm, suicidal thoughts, abuse, substance use) can never be summarised away.

Built by Piyush Desai as a take-home for the Amaha "AI Engineer" role (option 2: Notes Copilot).
All transcripts in this repo are **synthetic** and were written for this demo. No real patient data is used.

- Run locally: `pip install -r requirements.txt && uvicorn app.main:app` (works offline with the mock provider; set `LLM_PROVIDER`/`LLM_API_KEY` for a real model)
- Demo video (captioned): https://desaipiyush67-design.github.io/amaha-notes-copilot/

---

## The problem

Therapists spend a lot of time after each session writing notes. A copilot can draft the note, but in mental
health a draft that is wrong is worse than no draft:

1. **Privacy**: session content is some of the most sensitive data there is. It should not go to a third-party
   model with names and phone numbers in it.
2. **Trust**: a clinician must be able to check every sentence quickly. Invented facts are not acceptable.
3. **Safety**: a risk disclosure ("sometimes I think my family would be better off without me") must be the
   first thing the clinician sees, not a line lost in a summary.

## How it works

```mermaid
flowchart LR
    A[Transcript] --> B[Parse + number lines]
    B --> C[PII redaction<br/>names, emails, phones, IDs]
    C -- "reverse map stays in server memory" --> M[(Note store<br/>TTL, in-memory)]
    C -- "redacted text only" --> D[LLM extraction<br/>forced tool call -> Pydantic schema]
    D -- "invalid? one repair retry" --> D
    D --> E[Grounding checker<br/>cited lines must exist and support the claim]
    C --> F[Deterministic risk rules<br/>lexicon + screening/denial logic]
    E --> G[Merge risk: LLM flags + rule flags]
    F --> G
    G --> H[SOAP note<br/>risk banner first, every item cited]
    H --> M
    M -- "explicit request only" --> R[Re-identified note]
```

| Step | File | What it does |
|---|---|---|
| Parse | `app/transcript.py` | `Speaker: text` lines, numbered `L1..Ln`. These numbers are the citation keys. |
| Redact | `app/redact.py` | Emails, Indian/intl phone numbers, 12-digit IDs, names (context patterns like "my brother X", "Dr. X", greetings, named speakers, a name list, plus names the user types). Same person = same placeholder (`[PERSON_1]`). |
| Extract | `app/llm.py` | OpenAI-compatible `/chat/completions` with a **forced tool call** whose parameters are the Pydantic JSON schema (`app/schemas.py`). Temperature 0. If the output fails validation, the error is sent back once for a repair. |
| Ground | `app/grounding.py` | Every claim needs line numbers. No citation or a non-existent line = **rejected** (removed). Cited lines that share too few content words with the claim = **flagged** "needs review". |
| Risk | `app/risk.py` | Regex lexicon for 5 risk categories, run on every transcript. Understands screening: a therapist question answered with "No" = `denied`; an unclear answer = `unclear`; a disclosure = `endorsed`. Merged with the model's flags: union, strongest status wins, nothing is ever dropped. |
| Render | `app/render.py` | SOAP note in Markdown. Active risks go in a banner at the top. Denied risks are still recorded under "Risk screening". |
| API/UI | `app/main.py`, `app/static/index.html` | FastAPI + one HTML page. Click any `L12` tag to jump to the source line. |

### Schema (what the model must return)

`presenting_concerns`, `observations`, `key_themes`, `interventions`, `next_session_plan`: lists of
`{text, citations[]}` · `action_items`: `{description, owner: client|therapist|both, due, citations[]}` ·
`risk_flags`: `{category, status: endorsed|denied|unclear, severity, evidence, citations[]}`.
Extra fields are forbidden, so the model cannot smuggle in free text.

## Privacy and safety choices

- **Redact before the model call.** The LLM only ever sees `[PERSON_1]`, `[PHONE_1]`, etc. A test checks the
  exact HTTP payload sent to the provider contains no names, emails or phone numbers.
- **The reverse map never leaves the server.** It is held in memory with a TTL (30 min default) and is not in any
  API response. Real names are re-inserted only when the user clicks "Show with real names" (logged as an
  audit event), and the note can be deleted at any time.
- **Nothing on disk, no content in logs.** Logs contain note-id prefixes and timings, never transcript text.
  LLM error bodies are not echoed back (they can contain input).
- **Grounded or gone.** Uncited claims are removed; weakly supported ones are visibly tagged.
- **Risk is double-checked.** The model is asked to report risk, and deterministic rules run anyway. In the eval
  below, the mock model alone found 1 of 3 risk disclosures; with the rule cross-check, 3 of 3.
- **Denials are kept.** "Client denied suicidal ideation when screened (L19-L20)" is clinically useful, so it is
  written into the note, not silently dropped.
- **Web hardening.** Optional access token (`APP_ACCESS_TOKEN`), per-IP rate limit, input size limits,
  strict CSP / `X-Frame-Options` / `no-store` on API responses, UI renders with `textContent` only (no
  `innerHTML`, so transcript text cannot inject script), Docker image runs as a non-root user.
- **Human in the loop.** The output is labelled as a draft for clinician review.

## Run it locally

Needs Python 3.10+.

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt

uvicorn app.main:app --reload     # open http://127.0.0.1:8000  (API docs at /docs)
```

It runs **offline by default** with a deterministic mock model (`LLM_PROVIDER=mock`), so no API key is needed.
To use a real model, set the variables from `.env.example`, for example:

```bash
set LLM_PROVIDER=openai           # bash: export LLM_PROVIDER=openai
set LLM_API_KEY=sk-...
set LLM_MODEL=gpt-4o-mini
# Any OpenAI-compatible API works: Groq, OpenRouter, Together, Azure OpenAI, local Ollama/vLLM
# set LLM_BASE_URL=https://api.groq.com/openai/v1
```

Or with Docker:

```bash
docker build -t notes-copilot .
docker run -p 8000:8000 -e LLM_PROVIDER=mock notes-copilot
```

### API

| Method | Path | Notes |
|---|---|---|
| `POST` | `/api/notes` | `{transcript, known_names?}` -> redacted transcript, checked summary, risk flags, review list, metrics, Markdown note, `note_id` |
| `POST` | `/api/notes/{id}/reidentify` | Note with real names put back (server-side map) |
| `DELETE` | `/api/notes/{id}` | Forget the note and its PII map now |
| `GET` | `/api/samples`, `/api/samples/{name}` | Synthetic transcripts |
| `GET` | `/healthz` | Health check |

## Tests and evals

```bash
pytest                          # 38 tests: redaction, schema, citation checker, risk rules, provider, API
python -m evals.run_evals       # writes evals/results.md; exits 1 if a safety gate fails
LLM_PROVIDER=openai python -m evals.run_evals   # same eval against a real model
```

The eval set is 4 synthetic sessions (`data/transcripts/`) with hand-written expected facts
(`data/expected/`): work-related panic attacks, low mood with passive suicidal ideation after a job loss,
couple conflict with increased drinking, and exam stress with recent self-harm.

| Metric | Meaning |
|---|---|
| Fact coverage | Expected facts found **in the right section** of the final note |
| Citations valid | Claims whose line numbers exist |
| Supported | Claims whose cited lines actually back them (word overlap >= 30%) |
| Risk recall | Expected risk disclosures marked `endorsed`: model alone vs model + rules |
| False alarms | Risks marked `endorsed` that were not in the transcript |
| Denials kept | Risks the client denied on screening, recorded as `denied` |
| PII leaks | Known names/emails/phones still present in the text sent to the model |

Results with the offline mock provider:

| Transcript | Fact coverage | Citations valid | Supported | Risk recall (model only) | Risk recall (model + rules) | False alarms | Denials kept | PII leaks |
|---|---|---|---|---|---|---|---|---|
| 01_work_panic | 100% (11/11) | 100% | 100% | n/a | n/a | 0 | 100% | 0 |
| 02_low_mood_job_loss | 91% (10/11) | 100% | 94% | 0% | 100% | 0 | n/a | 0 |
| 03_couple_conflict | 90% (9/10) | 100% | 100% | 0% | 100% | 0 | 100% | 0 |
| 04_exam_stress_self_harm | 100% (12/12) | 100% | 100% | 100% | 100% | 0 | 100% | 0 |
| **All** | **95%** (42/44) | **100%** | **98%** | **33%** | **100%** | **0** | **100%** | **0** |

Honest reading of these numbers: the mock is an extractive heuristic, so high coverage mostly shows the
pipeline, schema and checks work end to end. Its naive risk detection is the point of the "model only" column:
the rules catch the passive suicidal ideation ("better off without me", "easier if I didn't wake up") and the
drinking that the model missed. Run the same script with a real model to compare providers or prompts.

## What I would do next

1. **Better PII detection**: add an NER model (Microsoft Presidio / spaCy) for names, places, employers and dates;
   measure redaction recall on a bigger labelled set.
2. **Semantic grounding**: replace word overlap with an NLI / LLM-judge check per claim, and track its agreement
   with clinicians.
3. **Bigger, harder eval set**: 50+ synthetic sessions written with clinicians, including Hindi-English code-mixing,
   sarcasm, and indirect risk language; run it in CI on every prompt or model change.
4. **Clinician feedback loop**: accept / edit / reject per line, and use the edits as eval data.
5. **Production privacy**: encrypted storage with a retention policy, per-clinic keys, an India-region or
   self-hosted model, audit logs, and a DPDP Act review.
6. **Long sessions**: chunk 50-minute transcripts, extract per chunk, then merge with citations preserved.
7. **Audio in**: speech-to-text with speaker diarisation, so the copilot works straight from a recording.

## Project layout

```
app/            FastAPI app, pipeline, redaction, risk rules, grounding, providers, UI
data/           synthetic transcripts + expected facts for evals
evals/          eval script and latest results
tests/          pytest suite (no network, no API key)
Dockerfile      container image (non-root)
render.yaml     one-click Render blueprint
```
