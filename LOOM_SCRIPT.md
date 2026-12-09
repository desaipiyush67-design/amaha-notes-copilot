# Loom script (2-3 minutes)

Setup before recording: open the deployed app in one tab and the GitHub README in another.
Speak slowly. Times are a guide.

---

**0:00 - Intro (15 s)**
Hi, I'm Piyush. This is my take-home for the AI Engineer role at Amaha.
I built option 2: a Notes Copilot.
It turns a session transcript into a clean SOAP note with follow-up actions.

**0:15 - The problem (20 s)**
In mental health, a wrong note is worse than no note.
So I focused on three things.
One: privacy. Two: every sentence must be checkable. Three: risk must never be missed.
All the data here is synthetic. I wrote it myself.

**0:35 - Demo (60 s)**
*(Pick "low mood job loss" from the sample list. Click Generate note.)*
First, the app removes names, phone numbers and emails.
On the left you can see exactly what the model saw. Only placeholders, like PERSON_1.
The real names stay on the server, in memory, and expire.

*(Point at the red banner.)*
At the top, there is a risk alert.
The client said, "my family would be better off without me."
That is passive suicidal ideation. It is shown first, not hidden in the summary.

*(Click an L-number tag.)*
Every line in the note cites transcript lines. I click one, and it jumps to the source.
Below, you see the SOAP note: concerns, interventions, themes, and follow-up actions with an owner and a due date.

*(Scroll to Guardrails.)*
Here are the guardrails. Claims with no citation are removed.
Claims with weak support are tagged "needs review".

**1:35 - How it works (35 s)**
*(Switch to the README diagram.)*
The backend is Python and FastAPI.
The model must answer through a tool call that matches a Pydantic schema.
If the output is invalid, it gets one repair try.
The provider is pluggable: any OpenAI-compatible API, or an offline mock for tests.
Risk is checked twice: by the model, and by deterministic rules.
The two are merged, and nothing is ever dropped.

**2:10 - Evals (20 s)**
*(Show the eval table.)*
I wrote four synthetic sessions with expected facts.
The eval measures fact coverage, citation validity, risk recall and PII leaks.
The model alone caught one of three risks. With the rule check, three of three. Zero PII leaks.
It runs in CI, and the build fails if a safety check fails.

**2:30 - Next steps and close (20 s)**
Next, I would add NER-based redaction, a semantic grounding check, and a bigger eval set made with clinicians.
I enjoy taking an idea all the way to deployment, safely.
Thank you for watching. I'd love to build this with you at Amaha.
