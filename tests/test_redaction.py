from app.pipeline import run
from app.llm import MockProvider
from app.redact import Redactor
from app.transcript import numbered, parse
from conftest import sample


def redact(text, known=None):
    r = Redactor()
    return r, r.redact_lines(parse(text), known)


def test_email_phone_and_names_are_replaced():
    r, lines = redact("Client: I'm Riya. Mail me at riya.s@example.com or call 98450 12345.\n"
                      "Therapist: Thanks Riya.\nClient: My boss Karan shouts a lot.")
    text = numbered(lines)
    for pii in ("Riya", "riya.s@example.com", "98450 12345", "Karan"):
        assert pii not in text
    assert "[EMAIL_1]" in text and "[PHONE_1]" in text
    assert r.counts == {"EMAIL": 1, "PHONE": 1, "PERSON": 2}


def test_same_person_gets_same_placeholder_and_first_name_matches_full_name():
    _, lines = redact("Client: My brother Vikram Rao called.\nTherapist: How was it with Vikram?\nClient: Fine.")
    assert "[PERSON_1]" in lines[0].text and "[PERSON_1]" in lines[1].text
    assert "Vikram" not in numbered(lines) and "Rao" not in numbered(lines)


def test_known_names_and_named_speakers_are_redacted():
    _, lines = redact("Zubin: I feel stuck.\nTherapist: Tell me more, Zubin.\nZubin: Work with Tanmay is hard.",
                      known=["Tanmay"])
    text = numbered(lines)
    assert "Zubin" not in text and "Tanmay" not in text


def test_helpline_and_ordinary_words_survive():
    _, lines = redact("Therapist: Save Tele-MANAS 14416.\nClient: Okay. Monday is fine.\nTherapist: Good.")
    text = numbered(lines)
    assert "14416" in text and "Monday" in text and "Okay" in text


def test_reidentify_roundtrip_and_map_never_in_api_payload():
    res = run(sample("01_work_panic"), MockProvider())
    public = str(res.public())
    for pii in ("Meera", "Rohit", "meera.k@example.com", "98450 12345"):
        assert pii not in public
    assert "meera.k@example.com" in res.redactor.reidentify(res.note_markdown)
