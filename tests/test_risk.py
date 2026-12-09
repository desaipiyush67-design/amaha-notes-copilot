from app import risk
from app.schemas import RiskFlag
from app.transcript import parse


def cats(text, status="endorsed"):
    return {f.category for f in risk.detect(parse(text)) if f.status == status}


def test_passive_suicidal_ideation_is_caught():
    t = ("Therapist: How are nights?\nClient: Sometimes I think my family would be better off without me.\n"
         "Client: Some nights I think it would be easier if I didn't wake up.")
    assert "suicidal_ideation" in cats(t)


def test_self_harm_and_substance_use():
    t = "Client: I scratched my arm with a compass.\nClient: I've been drinking more lately.\nTherapist: Okay."
    assert {"self_harm", "substance_use"} <= cats(t)


def test_screening_question_with_denial_is_recorded_as_denied():
    t = ("Therapist: Have you had any thoughts of harming yourself or ending your life?\n"
         "Client: No, nothing like that.\nTherapist: Thank you.")
    assert cats(t) == set()
    assert {"self_harm", "suicidal_ideation"} <= cats(t, "denied")


def test_screening_question_with_unclear_answer_is_unclear_not_denied():
    t = "Therapist: Any thoughts of ending your life?\nClient: I don't know, maybe.\nTherapist: Okay."
    assert "suicidal_ideation" in cats(t, "unclear")


def test_negated_statement_is_denied():
    assert "abuse" in cats("Client: He has never been violent.\nTherapist: Okay.\nClient: Yes.", "denied")


def test_merge_adds_rule_hits_the_model_missed_and_keeps_uncited_model_flags():
    lines = parse("Client: I sometimes want to die.\nTherapist: Thank you for telling me.\nClient: Yes.")
    model = [RiskFlag(category="substance_use", evidence="mentions wine", citations=[])]
    merged = risk.merge(model, risk.detect(lines), len(lines))
    by_cat = {f["category"]: f for f in merged}
    assert by_cat["suicidal_ideation"]["sources"] == ["rule"]
    assert by_cat["substance_use"]["needs_review"] is True         # kept, never dropped
    assert merged[0]["status"] == "endorsed"


def test_endorsed_beats_denied_when_merging():
    lines = parse("Client: I'm not cutting myself.\nClient: Actually I cut myself again last week.\nTherapist: Ok.")
    merged = risk.merge([], risk.detect(lines), len(lines))
    assert merged[0]["category"] == "self_harm" and merged[0]["status"] == "endorsed"
