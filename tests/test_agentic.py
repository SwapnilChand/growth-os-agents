import uuid
from functools import partial
from types import SimpleNamespace as NS

import httpx
import pytest

from app import agents, llm, prose, web, worker
from app.checks import one_person
from app.db import conn
from tests.test_agent import brief, call, fake, reply, sentence  # noqa: F401
from tests.test_flow import api, form, send  # noqa: F401

PAGE = {"url": "https://news.com/acme", "title": "Acme Q2 FY27 results", "publishedDate": "2026-11-04T00:00:00Z",
        "text": "# Q2 FY27\n\nAcme runs **2,500 stores** in India. Acme did 8 million eye tests in the quarter."}
STORES, TESTS = "Acme runs 2,500 stores in India.", "Acme did 8 million eye tests in the quarter."


@pytest.fixture
def exa(monkeypatch):
    monkeypatch.setenv("EXA_API_KEY", "k")
    monkeypatch.setattr(agents, "search_exa", lambda query, site=None: [PAGE])


def saves(claim, quote):
    return call("save_fact", claim=claim, quote=quote, source_url=PAGE["url"])


def test_from_a_company_to_a_lead(api, exa, monkeypatch):
    with conn() as c:
        c.execute("DELETE FROM jobs")
    seen = []

    def check_all(items, brief=""):
        seen.extend(items)
        return [("unsupported", "not in the source") if "9 million" in text else ("supported", "") for text, *_ in items]
    monkeypatch.setattr(agents, "check", lambda claim, sources, contexts=(): check_all([(claim, sources, contexts)])[0])
    monkeypatch.setattr(agents, "check_all", check_all)
    monkeypatch.setattr(agents, "review", lambda body, brief: [])
    good = [sentence("We run 2,500 stores.", "F1"), sentence("We did 8 million eye tests in Q2 FY27.", "F2")]
    researcher = fake(reply("tool_use", call("search_web", query="Acme")), reply("tool_use", call("read_page", url=PAGE["url"])),
                      reply("tool_use", saves("Acme runs 2,500 stores", STORES), saves("Acme did 8 million tests in Q2 FY27", TESTS)),
                      reply("end_turn"))
    writer = fake(reply("tool_use", call("submit_draft", sentences=[good[0], sentence("We did 9 million eye tests.", "F2")])),
                  reply("tool_use", call("submit_draft", sentences=good)), reply("end_turn"))
    monkeypatch.setattr(agents, "research", partial(agents.research, ask=researcher))
    monkeypatch.setattr(agents, "write", partial(agents.write, ask=writer))

    site = f"{uuid.uuid4().hex}.com"
    run = api.post("/companies", data={"name": "Acme", "website": site}, follow_redirects=False).headers["location"]
    client = run.split("company=")[1]
    assert worker.work_once()
    assert api.get(run.replace("/logs/", "/runs/")).json()["status"] == "done"

    camp = api.post("/campaigns", json={"client_id": client, "goal": "sales", "audience": "HR", "offer": "x", "cta": "x"}).json()["id"]
    written = api.post(f"/campaigns/{camp}/write").json()["id"]
    assert worker.work_once() and not worker.work_once()
    assert api.get(f"/runs/{written}").json()["status"] == "done"
    assert "9 million" in writer.seen[1][-1]["content"][0]["content"]
    assert any("Q2 FY27" in contexts[0] for text, _, contexts in seen if text.startswith("We did 8 million"))

    with conn() as c:
        post, body, status = c.execute("SELECT id, body, status FROM posts WHERE client_id = %s", (client,)).fetchone()
    assert (body, status) == ("We run 2,500 stores. We did 8 million eye tests in Q2 FY27.", "draft")
    assert api.post(f"/review/{post}/approved", follow_redirects=False).status_code == 303
    assert send(api, form(str(post))).json() == {"new": True}
    assert api.get(f"/campaigns/{camp}/funnel").json() == {"posts": 1, "leads": 1}


def test_when_exa_is_down_the_agent_is_told_and_can_use_wikipedia(brief, exa, monkeypatch):
    def down(query, site=None):
        raise RuntimeError("exa timed out")
    monkeypatch.setattr(agents, "search_exa", down)
    monkeypatch.setattr(agents, "search_wikipedia", lambda query: "Acme: https://en.wikipedia.org/wiki/Acme")
    ask = fake(reply("tool_use", call("search_web", query="x")), reply("tool_use", call("search_wikipedia", query="x")), reply("end_turn"))
    run = agents.start_run(brief[0], "researcher")
    agents.research(run, brief[0], "Acme", "acme.com", ask=ask)
    assert "exa timed out" in ask.seen[1][-1]["content"][0]["content"]
    assert "wikipedia.org" in ask.seen[2][-1]["content"][0]["content"]
    with conn() as c:
        assert c.execute("SELECT status FROM agent_runs WHERE id = %s", (run,)).fetchone()[0] == "done"


@pytest.mark.parametrize("url", ["http://127.0.0.1:5433", "http://169.254.169.254/", "https://not-in-the-results.com/"])
def test_the_agent_cannot_open_a_page_that_search_did_not_return(brief, exa, url):
    tools = agents.researcher_tools(brief[0], "Acme", "acme.com")[1]
    tools["search_web"](query="x")
    with pytest.raises(ValueError):
        tools["read_page"](url=url)


def test_exa_results_without_text_or_https_are_dropped(monkeypatch):
    sent = {}
    pages = [PAGE, PAGE | {"text": ""}, PAGE | {"url": "javascript:alert(1)"}, PAGE | {"url": "http://plain.com"}]

    def post(url, **kw):
        sent.update(kw)
        return NS(raise_for_status=lambda: None, json=lambda: {"results": pages})
    monkeypatch.setenv("EXA_API_KEY", "k")
    monkeypatch.setattr(web.httpx, "post", post)
    assert web.search_exa("x", "acme.com") == [PAGE]
    assert sent["json"]["includeDomains"] == ["acme.com"]


@pytest.mark.parametrize("answer, works", [("1. One.\n2. Two.", True), ("1. One and two.", False), ("2. Two.\n1. One.", False), (None, False)])
def test_prose_must_return_every_sentence_in_order(monkeypatch, answer, works):
    out = NS(choices=[NS(message=NS(content=answer))])
    monkeypatch.setenv("SLASHY_API_KEY", "k")
    monkeypatch.setattr(prose.openai, "OpenAI", lambda **kw: NS(chat=NS(completions=NS(create=lambda **kw: out))))
    if works:
        assert prose.reword(["a", "b"]) == ["One.", "Two."]
    else:
        with pytest.raises(ValueError):
            prose.reword(["a", "b"])


def test_calls_go_through_langfuse_only_when_its_key_is_set(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    make = llm._client.__wrapped__
    assert "langfuse" not in str(make().base_url)
    monkeypatch.setenv("LANGFUSE_GATEWAY_KEY", "gateway-key")
    monkeypatch.setenv("LANGFUSE_GATEWAY_HOST", "https://gateway.langfuse.example/")
    assert str(make().base_url) == "https://gateway.langfuse.example/openai/v1/" and make().api_key == "gateway-key"


@pytest.mark.parametrize("text", ["DM me to book a day.", "I think it matters.", "I'm proud of it.", "Ask for my team.", "Send a DM."])
def test_a_company_page_never_speaks_as_one_person(brief, monkeypatch, text):
    monkeypatch.setattr(agents, "check_all", lambda items, brief="": [("no_claim", "")] * len(items))
    submit = agents.writer_tools(agents.start_run(brief[0], "writer"), *brief, "", {})[1]["submit_draft"]
    with pytest.raises(ValueError, match="company is speaking"):
        submit(sentences=[sentence(text)])


def test_ordinary_company_words_are_allowed():
    assert not one_person("We bring our team to you. Fill in the form and tell us when. Some admin time helps. Mexico is next.")


@pytest.mark.parametrize("first, second, calls", [("timeout", 200, 2), (429, 200, 2), (503, 200, 2), (503, 503, 2), (401, 200, 1)])
def test_exa_is_tried_twice_but_only_for_short_problems(monkeypatch, first, second, calls):
    answers, seen = [first, second], []

    def post(url, **kw):
        answer = answers[len(seen)]
        seen.append(answer)
        if answer == "timeout":
            raise httpx.ReadTimeout("slow")
        return httpx.Response(answer, json={"results": [PAGE]}, request=httpx.Request("POST", url))
    monkeypatch.setenv("EXA_API_KEY", "k")
    monkeypatch.setattr(web.httpx, "post", post)
    monkeypatch.setattr(web.time, "sleep", lambda seconds: None)
    if calls == 2 and second == 200:
        assert web.search_exa("x") == [PAGE]
    else:
        with pytest.raises(httpx.HTTPStatusError):
            web.search_exa("x")
    assert len(seen) == calls
