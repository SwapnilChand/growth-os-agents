import base64
import copy
import hashlib
import hmac
import json
import pathlib
import re
import uuid
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from app import page
from app.db import conn
from app.main import NewCampaign, app

SAMPLE = json.loads((pathlib.Path(__file__).parent / "sample_tally.json").read_text())


@pytest.fixture
def api():
    with TestClient(app) as c:
        c.auth = ("asha", "correct-horse")
        yield c


def new_post(api):
    client = api.post("/clients", json={"name": "Acme", "website": f"{uuid.uuid4().hex}.com"}).json()
    camp = api.post("/campaigns", json={"client_id": client["id"], "goal": "sales", "audience": "CFOs",
                                        "offer": "free audit", "cta": "book a call"}).json()
    return camp["id"], api.post(f"/campaigns/{camp['id']}/posts", json={"body": "test post"}).json()["id"]


def send(api, payload):
    """Post a form response the way Tally does, signed with the shared secret."""
    raw = json.dumps(payload).encode()
    signature = base64.b64encode(hmac.new(b"form-secret", raw, hashlib.sha256).digest()).decode()
    return api.post("/webhooks/form", content=raw, headers={"Tally-Signature": signature})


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
    assert send(api, payload).json() == {"new": True}
    assert send(api, payload).json() == {"new": False}
    assert api.get(f"/campaigns/{camp}/funnel").json() == {"posts": 1, "leads": 1}


def test_unknown_post_id_still_keeps_the_lead(api):
    for bad in ("does-not-exist", str(uuid.uuid4()), None):
        assert send(api, form(bad)).json() == {"new": True}


def test_dropdown_ids_become_text():
    from app.main import read_answers
    assert read_answers(SAMPLE["data"]["fields"])[1]["Company size"] == "200-500"


def test_signature(api, monkeypatch):
    monkeypatch.setenv("TALLY_SIGNING_SECRET", "s3cret")
    raw = json.dumps(form(None)).encode()
    good = base64.b64encode(hmac.new(b"s3cret", raw, hashlib.sha256).digest()).decode()
    assert api.post("/webhooks/form", content=raw).status_code == 401
    assert api.post("/webhooks/form", content=raw, headers={"Tally-Signature": good}).status_code == 200
    monkeypatch.setenv("TALLY_SIGNING_SECRET", "")
    assert api.post("/webhooks/form", content=raw).status_code == 503


def test_a_form_we_cannot_store_is_refused_not_crashed(api):
    payload = form(None)
    payload["data"]["fields"][0]["value"] = "bad \x00 character"
    assert send(api, payload).status_code == 422


def test_only_a_reviewer_gets_in(api):
    api.auth = None
    assert api.get("/").status_code == 401
    assert api.post("/clients", json={"name": "A", "website": "a.com"}).status_code == 401
    for wrong in (("asha", "guess"), ("asha", ""), ("nobody", ""), ("", "")):
        assert api.get("/", auth=wrong).status_code == 401
    assert api.get("/", auth=("ravi", "battery-staple")).status_code == 200


def test_no_reviewers_means_nobody_gets_in(api, monkeypatch):
    monkeypatch.setenv("REVIEWERS", "")
    assert api.get("/").status_code == 401
    monkeypatch.setenv("REVIEWERS", "asha:")
    assert api.get("/", auth=("asha", "")).status_code == 401


def test_approval_records_who_and_happens_once(api):
    _, post = new_post(api)
    assert api.post(f"/review/{post}/approved", follow_redirects=False).status_code == 303
    assert api.post(f"/review/{post}/rejected").status_code == 409
    with conn() as c:
        who, when, status = c.execute("SELECT reviewed_by, reviewed_at, status FROM posts WHERE id = %s", (post,)).fetchone()
    assert (who, status) == ("asha", "approved") and when


def test_another_site_cannot_approve(api):
    _, post = new_post(api)
    assert api.post(f"/review/{post}/approved", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert api.post(f"/review/{post}/approved", headers={"Origin": "https://evil.example"}).status_code == 403
    assert api.post(f"/review/{post}/approved", headers={"Origin": "http://testserver"}, follow_redirects=False).status_code == 303


def test_starting_an_agent_only_queues_it(api):
    client = api.post("/clients", json={"name": "Acme", "website": f"{uuid.uuid4().hex}.com"}).json()["id"]
    run = api.post(f"/clients/{client}/research").json()["id"]
    assert api.get(f"/runs/{run}").json()["status"] == "queued"
    camp = api.post("/campaigns", json={"client_id": client, "goal": "sales", "audience": "x", "offer": "x", "cta": "x"}).json()
    assert api.post(f"/campaigns/{camp['id']}/write").status_code == 409


def test_the_api_and_the_database_accept_the_same_goals(api):
    api_goals = set(get_args(NewCampaign.model_fields["goal"].annotation))
    with conn() as c:
        rule = c.execute("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'campaigns_goal_check'").fetchone()[0]
    assert set(re.findall(r"'(\w+)'", rule)) == api_goals == {"sales", "fundraising", "thought_leadership"}


def test_the_pages_open_only_after_sign_in(api):
    client = api.post("/clients", json={"name": "Page Co", "website": f"{uuid.uuid4().hex}.com"}).json()["id"]
    run_id = api.post(f"/clients/{client}/research").json()["id"]
    for path in [*page.PAGES, f"/logs/{run_id}"]:
        assert api.get(path).status_code == 200
        assert api.get(path, auth=("asha", "wrong")).status_code == 401
    assert "queued" in api.get(f"/logs/{run_id}").text
    assert api.get(f"/logs/{uuid.uuid4()}").status_code == 404


def test_a_company_can_be_added_from_the_page(api):
    site = f"{uuid.uuid4().hex}.com"
    added = api.post("/companies", data={"name": "<b>Acme", "website": f"https://www.{site}/about"}, follow_redirects=False)
    assert added.status_code == 303
    assert api.get(added.headers["location"].replace("/logs/", "/runs/")).json()["status"] == "queued"
    idle = api.post("/clients", json={"name": "Idle", "website": f"{uuid.uuid4().hex}.com"}).json()["id"]
    listed = api.get("/companies").text
    assert f'action="/companies/{idle}/research"><button>Start research' in listed
    assert site in listed and "&lt;b&gt;Acme" in listed and "<b>Acme" not in listed
    assert api.post("/companies", data={"name": "Again", "website": site}).status_code == 409
    assert api.post("/companies", data={"name": "", "website": "nope"}).status_code == 422


def test_the_company_menu_filters_every_page_and_is_remembered(api):
    ids, sites = [], []
    for name in ("Kestrel", "Marmot"):
        site = f"{name.lower()}-{uuid.uuid4().hex}.com"
        client = api.post("/clients", json={"name": name, "website": site}).json()["id"]
        camp = api.post("/campaigns", json={"client_id": client, "goal": "sales", "audience": site, "offer": "x", "cta": "x"}).json()["id"]
        api.post(f"/campaigns/{camp}/posts", json={"body": site})
        api.post(f"/clients/{client}/research")
        with conn() as c:
            c.execute("INSERT INTO facts (client_id, claim, quote, source_url) VALUES (%s, %s, 'q', 'https://a.com')", (client, site))
        ids.append(client)
        sites.append(site)
    for path in ("/drafts", "/facts"):
        one = api.get(f"{path}?company={ids[0]}").text
        assert sites[0] in one and sites[1] not in one
        assert sites[0] in api.get(path).text and sites[1] in api.get(path).text
    for path in ("/", "/logs"):
        one = api.get(f"{path}?company={ids[0]}").text
        assert "<td>Kestrel</td>" in one and "<td>Marmot</td>" not in one
    for path in ("/", "/companies", "/campaigns", "/drafts", "/facts", "/logs", "/guide"):
        one = api.get(f"{path}?company={ids[0]}").text
        assert f'<option value="{ids[0]}" selected>' in one and f'href="/facts?company={ids[0]}"' in one
    for odd in ("", "nope", str(uuid.uuid4())):
        assert api.get(f"/drafts?company={odd}").status_code == 200


def test_a_campaign_can_be_added_and_written_from_the_page(api):
    client = api.post("/clients", json={"name": "Acme", "website": f"{uuid.uuid4().hex}.com"}).json()["id"]
    typed = {"client_id": client, "goal": "sales", "audience": "<b>CFOs", "offer": "free audit", "cta": "book a call"}
    added = api.post("/campaigns/new", data=typed, follow_redirects=False)
    assert added.status_code == 303 and added.headers["location"] == f"/campaigns?company={client}"
    listed = api.get(added.headers["location"]).text
    assert "&lt;b&gt;CFOs" in listed and "<b>CFOs" not in listed and "Research it first" in listed and '/draft"' not in listed
    with conn() as c:
        camp = c.execute("SELECT id FROM campaigns WHERE client_id = %s", (client,)).fetchone()[0]
        assert api.post(f"/campaigns/{camp}/draft").status_code == 409
        c.execute("INSERT INTO facts (client_id, claim, quote, source_url) VALUES (%s, 'a', 'q', 'https://a.com')", (client,))
    assert f'action="/campaigns/{camp}/draft"><button>Write a post' in api.get("/campaigns").text
    started = api.post(f"/campaigns/{camp}/draft", follow_redirects=False)
    assert started.status_code == 303
    run = started.headers["location"].split("?")[0]
    assert api.get(run.replace("/logs/", "/runs/")).json()["agent"] == "writer"
    listed = api.get(f"/campaigns?company={client}").text
    assert f'href="{run}?company={client}">Writing now' in listed and "Write a post</button>" not in listed
    for wrong in ({"audience": " "}, {"client_id": "nope"}, {"client_id": str(uuid.uuid4())}, {"goal": "hiring"}):
        answer = api.post("/campaigns/new", data=typed | wrong)
        assert answer.status_code == 422 and "fill in every field" in answer.text and "free audit" in answer.text
    assert api.post("/campaigns/new", data=typed, headers={"sec-fetch-site": "cross-site"}).status_code == 403
