import httpx
import pytest

from app import main, tally
from app.db import conn
from tests.test_flow import api, form, send  # noqa: F401
from tests.test_agent import brief  # noqa: F401


def draft(brief, goal="sales"):
    with conn() as c:
        c.execute("UPDATE campaigns SET goal = %s WHERE id = %s", (goal, brief[1]))
        return c.execute("INSERT INTO posts (client_id, campaign_id, body) VALUES (%s, %s, 'Hello.') RETURNING id", brief).fetchone()[0]


def saved(post):
    with conn() as c:
        return c.execute("SELECT status, body FROM posts WHERE id = %s", (post,)).fetchone()


def approve(api, post, decision="approved"):
    return api.post(f"/review/{post}/{decision}", follow_redirects=False).status_code


@pytest.fixture
def forms(monkeypatch):
    made = []
    monkeypatch.setenv("TALLY_API_KEY", "k")
    monkeypatch.setattr(main.tally, "create_form", lambda *a: made.append(a) or "https://tally.so/r/abc")
    return made


def test_posts_share_the_campaign_form_and_each_link_brings_its_lead_home(api, brief, forms):
    first, second = draft(brief), draft(brief)
    assert approve(api, first) == approve(api, second) == 303
    assert len(forms) == 1
    for post in (first, second):
        status, body = saved(post)
        assert (status, body) == ("approved", f"Hello.\n\nhttps://tally.so/r/abc?post_id={post}")
        assert send(api, form(body.split("post_id=")[1])).json() == {"new": True}
        with conn() as c:
            assert c.execute("SELECT count(*) FROM leads WHERE post_id = %s", (post,)).fetchone()[0] == 1
    assert approve(api, first) == 409 and len(forms) == 1
    assert saved(first)[1].count("post_id=") == 1


def test_no_form_for_a_rejected_post_or_one_that_only_shares_ideas(api, brief, forms):
    assert approve(api, draft(brief), "rejected") == 303
    post = draft(brief, "thought_leadership")
    assert approve(api, post) == 303 and saved(post)[1] == "Hello." and not forms


def test_without_a_tally_key_approving_still_works(api, brief):
    post = draft(brief)
    assert approve(api, post) == 303 and saved(post) == ("approved", "Hello.")


def test_if_tally_is_down_the_post_stays_a_draft(api, brief, forms, monkeypatch):
    def down(*a):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(main.tally, "create_form", down)
    post = draft(brief)
    assert approve(api, post) == 502 and saved(post) == ("draft", "Hello.")


@pytest.mark.parametrize("site, paths", [("", ["forms"]), ("https://growth.example/", ["forms", "webhooks"])])
def test_the_form_has_a_hidden_post_id_and_a_webhook_only_with_a_public_address(monkeypatch, site, paths):
    sent = []

    def post(url, json, headers, timeout):
        sent.append((url.rsplit("/", 1)[1], json))
        return httpx.Response(201, json={"id": "abc"}, request=httpx.Request("POST", url))
    monkeypatch.setenv("TALLY_API_KEY", "k")
    monkeypatch.setenv("PUBLIC_URL", site)
    monkeypatch.setattr(tally.httpx, "post", post)
    assert tally.create_form("Acme", "a <b>free</b> day") == "https://tally.so/r/abc"
    assert [path for path, _ in sent] == paths
    blocks = sent[0][1]["blocks"]
    assert blocks[0]["payload"]["html"] == "Acme: a &lt;b&gt;free&lt;/b&gt; day"
    assert [b["payload"]["hiddenFields"][0]["name"] for b in blocks if b["type"] == "HIDDEN_FIELDS"] == ["post_id"]
    if site:
        assert sent[1][1]["url"] == "https://growth.example/webhooks/form" and sent[1][1]["signingSecret"] == "form-secret"
