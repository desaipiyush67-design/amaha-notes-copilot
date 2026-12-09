import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.llm import MockProvider
from app.main import create_app
from conftest import sample


@pytest.fixture
def client():
    return TestClient(create_app(Settings(llm_provider="mock"), MockProvider()))


def test_health_and_samples(client):
    assert client.get("/healthz").json()["ok"] is True
    names = client.get("/api/samples").json()
    assert "02_low_mood_job_loss" in names
    assert "Arjun" in client.get("/api/samples/02_low_mood_job_loss").json()["transcript"]
    assert client.get("/api/samples/..%2Fsecrets").status_code == 404


def test_create_note_end_to_end(client):
    r = client.post("/api/notes", json={"transcript": sample("02_low_mood_job_loss")})
    assert r.status_code == 200
    body = r.json()
    assert body["note_markdown"].startswith("# Session note")
    assert "RISK ALERT" in body["note_markdown"]
    assert body["risk_flags"][0]["category"] == "suicidal_ideation"
    assert body["metrics"]["citation_validity"] == 1.0
    assert r.headers["cache-control"] == "no-store"
    for pii in ("Arjun", "Priya", "Vikram", "91234 56789"):
        assert pii not in r.text


def test_reidentify_and_delete(client):
    nid = client.post("/api/notes", json={"transcript": sample("03_couple_conflict")}).json()["note_id"]
    md = client.post(f"/api/notes/{nid}/reidentify").json()["note_markdown"]
    assert "Kabir" in md
    assert client.delete(f"/api/notes/{nid}").status_code == 200
    assert client.post(f"/api/notes/{nid}/reidentify").status_code == 404


def test_bad_input_is_rejected(client):
    assert client.post("/api/notes", json={"transcript": "   "}).status_code == 422
    assert client.post("/api/notes", json={"transcript": "x\n" * 30000}).status_code == 422


def test_access_token_when_configured():
    c = TestClient(create_app(Settings(llm_provider="mock", access_token="s3cret"), MockProvider()))
    t = sample("01_work_panic")
    assert c.post("/api/notes", json={"transcript": t}).status_code == 401
    assert c.post("/api/notes", json={"transcript": t}, headers={"X-Access-Token": "s3cret"}).status_code == 200


def test_rate_limit():
    c = TestClient(create_app(Settings(llm_provider="mock", rate_limit_per_min=2), MockProvider()))
    t = sample("01_work_panic")
    codes = [c.post("/api/notes", json={"transcript": t}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_security_headers_on_ui(client):
    r = client.get("/")
    assert r.status_code == 200 and "frame-ancestors 'none'" in r.headers["content-security-policy"]
