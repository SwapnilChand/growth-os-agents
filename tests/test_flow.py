# The finish line. Make these pass: uv run pytest -q
# They only describe behaviour, so you choose your own column and field names.
import json
import pathlib

from fastapi.testclient import TestClient

from app.main import app

SAMPLE = json.loads((pathlib.Path(__file__).parent / "sample_tally.json").read_text())


def test_health():
    with TestClient(app) as c:
        assert c.get("/health").json() == {"ok": True}


def test_form_submit_becomes_a_tagged_lead():
    with TestClient(app) as c:
        camp = c.post("/campaigns", json={"goal": "sales", "audience": "CFOs at mid-size manufacturers",
                                          "offer": "free audit", "cta": "book a call"}).json()
        post = c.post(f"/campaigns/{camp['id']}/posts", json={"body": "test post"}).json()
        payload = json.loads(json.dumps(SAMPLE))
        payload["data"]["fields"][-1]["value"] = str(post["id"])
        r = c.post("/webhooks/form", json=payload)
        assert r.status_code == 200
        funnel = c.get(f"/campaigns/{camp['id']}/funnel").json()
        assert funnel["leads"] >= 1


def test_unknown_post_id_does_not_crash():
    with TestClient(app) as c:
        payload = json.loads(json.dumps(SAMPLE))
        payload["data"]["fields"][-1]["value"] = "does-not-exist"
        assert c.post("/webhooks/form", json=payload).status_code in (200, 202, 400, 404, 422)
