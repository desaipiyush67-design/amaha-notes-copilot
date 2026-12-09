import pytest
from pydantic import ValidationError

from app.schemas import SessionSummary

VALID = {
    "presenting_concerns": [{"text": "Panic attacks before meetings", "citations": [2]}],
    "risk_flags": [{"category": "self_harm", "status": "denied", "severity": "low",
                    "evidence": "No, nothing like that.", "citations": [20]}],
    "action_items": [{"description": "Keep a thought record", "owner": "client", "due": "this week",
                      "citations": [21]}],
}


def test_valid_summary_parses_with_defaults():
    s = SessionSummary.model_validate(VALID)
    assert s.observations == [] and s.action_items[0].owner == "client"


@pytest.mark.parametrize("patch", [
    {"unknown_field": []},                                                   # extra keys forbidden
    {"action_items": [{"description": "x y z", "owner": "doctor", "citations": [1]}]},  # bad owner
    {"risk_flags": [{"category": "sadness", "evidence": "x", "citations": [1]}]},       # bad category
    {"presenting_concerns": [{"text": "ok", "citations": [1]}]},             # too short
    {"presenting_concerns": [{"text": "Valid text", "citations": ["L2"]}]},  # citations are ints
])
def test_invalid_summaries_are_rejected(patch):
    with pytest.raises(ValidationError):
        SessionSummary.model_validate({**VALID, **patch})


def test_json_schema_is_tool_ready():
    schema = SessionSummary.model_json_schema()
    assert schema["type"] == "object" and "risk_flags" in schema["properties"]
