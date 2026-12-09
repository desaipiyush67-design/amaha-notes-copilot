import json

import httpx
import pytest

from app.llm import LLMError, OpenAICompatProvider
from app.pipeline import run
from conftest import sample

GOOD = {"presenting_concerns": [{"text": "Panic attacks before team meetings", "citations": [2]}]}


def provider(replies, seen):
    replies = list(replies)

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        seen.append(body)
        args = replies.pop(0)
        msg = {"role": "assistant", "content": None,
               "tool_calls": [{"id": "c1", "type": "function",
                               "function": {"name": "record_session_summary", "arguments": args}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}]})

    return OpenAICompatProvider("https://llm.test/v1", "sk-test", "test-model",
                                transport=httpx.MockTransport(handler))


def test_tool_call_is_forced_and_parsed():
    seen = []
    res = run(sample("01_work_panic"), provider([json.dumps(GOOD)], seen))
    req = seen[0]
    assert req["tool_choice"]["function"]["name"] == "record_session_summary"
    assert req["temperature"] == 0
    assert res.summary["presenting_concerns"][0]["citations"] == [2]


def test_llm_only_sees_redacted_text():
    seen = []
    run(sample("01_work_panic"), provider([json.dumps(GOOD)], seen))
    sent = json.dumps(seen[0]["messages"])
    for pii in ("Meera", "Rohit", "meera.k@example.com", "98450 12345"):
        assert pii not in sent
    assert "[PERSON_1]" in sent


def test_invalid_output_gets_one_repair_retry():
    seen = []
    res = run(sample("01_work_panic"), provider(['{"presenting_concerns": "oops"}', json.dumps(GOOD)], seen))
    assert len(seen) == 2 and "failed schema validation" in json.dumps(seen[1]["messages"])
    assert res.summary["presenting_concerns"]


def test_gives_up_after_two_invalid_outputs():
    with pytest.raises(LLMError):
        run(sample("01_work_panic"), provider(["not json", "still not json"], []))


def test_missing_api_key_fails_fast():
    with pytest.raises(LLMError):
        OpenAICompatProvider("https://llm.test/v1", "", "m")


def test_model_that_misses_risk_is_backed_up_by_rules():
    res = run(sample("02_low_mood_job_loss"), provider([json.dumps({})], []))
    assert any(f["category"] == "suicidal_ideation" and f["status"] == "endorsed" for f in res.risk_flags)
    assert "RISK ALERT" in res.note_markdown
