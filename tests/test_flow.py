import base64
import copy
import hashlib
import hmac
import json
import pathlib
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app

SAMPLE = json.loads((pathlib.Path(__file__).parent / "sample_tally.json").read_text())


@pytest.fixture
def api():
    with TestClient(app) as c:
        yield c


def new_post(api):
    client = api.post("/clients", json={"name": "Acme", "website": f"{uuid.uuid4().hex}.com"}).json()
    camp = api.post("/campaigns", json={"client_id": client["id"], "goal": "sales", "audience": "CFOs",
                                        "offer": "free audit", "cta": "book a call"}).json()
    return camp["id"], api.post(f"/campaigns/{camp['id']}/posts", json={"body": "test post"}).json()["id"]


def form(post_id):
    payload = copy.deepcopy(SAMPLE)
    payload["data"]["submissionId"] = uuid.uuid4().hex
    payload["data"]["fields"][-1]["value"] = post_id
    return payload


def test_health(api):
    assert api.get("/health").json() == {"ok": True}


def test_same_website_is_refused(api):
    site = f"{uuid.uuid4().hex}.com"
    assert api.post("/clients", json={"name": "A", "website": site}).status_code == 201
    assert api.post("/clients", json={"name": "B", "website": f"https://www.{site}/about"}).status_code == 409


def test_form_sent_twice_is_one_lead(api):
    camp, post = new_post(api)
    payload = form(post)
    assert api.post("/webhooks/form", json=payload).json() == {"new": True}
    assert api.post("/webhooks/form", json=payload).json() == {"new": False}
    assert api.get(f"/campaigns/{camp}/funnel").json() == {"posts": 1, "leads": 1}


def test_unknown_post_id_still_keeps_the_lead(api):
    for bad in ("does-not-exist", str(uuid.uuid4()), None):
        assert api.post("/webhooks/form", json=form(bad)).json() == {"new": True}


def test_dropdown_ids_become_text():
    from app.main import read_answers
    assert read_answers(SAMPLE["data"]["fields"])[1]["Company size"] == "200-500"


def test_signature(api, monkeypatch):
    monkeypatch.setenv("TALLY_SIGNING_SECRET", "s3cret")
    raw = json.dumps(form(None)).encode()
    good = base64.b64encode(hmac.new(b"s3cret", raw, hashlib.sha256).digest()).decode()
    assert api.post("/webhooks/form", content=raw).status_code == 401
    assert api.post("/webhooks/form", content=raw, headers={"Tally-Signature": good}).status_code == 200
