from app.grounding import check, support_score
from app.schemas import SessionSummary
from app.transcript import parse

LINES = parse("Therapist: How was the week?\n"
              "Client: I had two panic attacks before team meetings.\n"
              "Therapist: Let's practise a breathing exercise.\n"
              "Client: I will keep a thought record this week.")


def run(**sections):
    return check(SessionSummary.model_validate(sections), LINES)


def test_supported_claim_is_kept():
    data, rep = run(presenting_concerns=[{"text": "Panic attacks before team meetings", "citations": [2]}])
    assert len(data["presenting_concerns"]) == 1 and rep["citation_validity"] == 1.0
    assert not rep["flagged"]


def test_uncited_claim_is_rejected():
    data, rep = run(presenting_concerns=[{"text": "Panic attacks before team meetings", "citations": []}])
    assert data["presenting_concerns"] == []
    assert rep["rejected"][0]["reason"] == "no citation"


def test_out_of_range_citation_is_rejected():
    data, rep = run(interventions=[{"text": "Breathing exercise", "citations": [3, 99]}])
    assert data["interventions"] == [] and "99" in rep["rejected"][0]["reason"]


def test_unsupported_claim_is_flagged_not_silently_kept():
    data, rep = run(presenting_concerns=[{"text": "Client was prescribed sertraline by a psychiatrist",
                                          "citations": [2]}])
    assert data["presenting_concerns"][0]["needs_review"] is True
    assert rep["flagged"] and rep["supported_rate"] == 0.0


def test_action_items_are_checked_too():
    data, rep = run(action_items=[{"description": "Keep a thought record", "owner": "client",
                                   "citations": [4]},
                                  {"description": "Start yoga classes", "owner": "client"}])
    assert len(data["action_items"]) == 1 and len(rep["rejected"]) == 1


def test_support_score_ignores_framing_words():
    assert support_score("Client reports panic attacks", ["I had panic attacks"]) == 1.0
