import uuid
from types import SimpleNamespace as NS

import pytest

from app import agents
from app.db import apply_schema, conn
from app.loop import run_agent


def call(name, **args):
    block = {"type": "tool_use", "id": uuid.uuid4().hex, "name": name, "input": args}
    return NS(**block, model_dump=lambda mode: block)


def reply(stop, *content):
    return NS(stop_reason=stop, content=list(content),
              usage=NS(input_tokens=10, output_tokens=5))


def fake(*replies):
    """Returns the replies in order and remembers what the model was shown each time."""
    left, seen = list(replies), []

    def ask(system, messages, specs):
        seen.append(list(messages))
        return left.pop(0)
    ask.seen = seen
    return ask


def test_tool_result_goes_back_to_the_model():
    both = reply("tool_use", call("add", a=2, b=3), call("add", a=1, b=1))
    ask = fake(both, reply("end_turn"))
    assert run_agent("s", "t", [], {"add": lambda a, b: str(a + b)}, ask) == "done"
    last = ask.seen[1][-1]
    assert last["role"] == "user"
    assert [r["content"] for r in last["content"]] == ["5", "2"]
    assert [r["tool_use_id"] for r in last["content"]] == [b.id for b in both.content]


def test_tool_error_is_shown_to_the_model_not_raised():
    def broken():
        raise ValueError("page not found")
    ask = fake(reply("tool_use", call("broken")), reply("end_turn"))
    assert run_agent("s", "t", [], {"broken": broken}, ask) == "done"
    result = ask.seen[1][-1]["content"][0]
    assert result["is_error"] is True and "page not found" in result["content"]


def test_stops_at_the_step_limit():
    ask = fake(*[reply("tool_use", call("noop")) for _ in range(5)])
    assert run_agent("s", "t", [], {"noop": lambda: "ok"}, ask, max_steps=3) == "step_limit"
    assert len(ask.seen) == 3


def test_a_reply_that_was_cut_short_runs_nothing():
    ran = []
    ask = fake(reply("incomplete", call("noop")), reply("end_turn"))
    assert run_agent("s", "t", [], {"noop": lambda: ran.append(1)}, ask) == "done"
    assert not ran
    assert ask.seen[1] == [{"role": "user", "content": "t"}]


def test_a_failed_reply_stops_the_run():
    assert run_agent("s", "t", [], {}, fake(reply("failed"))) == "failed"


@pytest.fixture
def brief():
    apply_schema()
    with conn() as c:
        client = c.execute("INSERT INTO clients (name, website) VALUES ('Acme', %s) RETURNING id",
                           (f"{uuid.uuid4().hex}.com",)).fetchone()[0]
        camp = c.execute("INSERT INTO campaigns (client_id, goal, audience, offer, cta) VALUES "
                         "(%s, 'sales', 'x', 'x', 'x') RETURNING id", (client,)).fetchone()[0]
    return client, camp


def sentence(text, *facts):
    return {"text": text, "facts": list(facts), "new_paragraph": False}


def run_writer(brief, monkeypatch, *drafts, refuse=(), notes=(), ends=("done", None)):
    """Play these drafts through the Writer. The fake Fact checker refuses the sentences in refuse."""
    client, camp = brief
    with conn() as c:
        c.execute("INSERT INTO facts (client_id, claim, quote, source_url) VALUES "
                  "(%s, 'Has 2,500 stores', 'It runs 2,500 stores', 'https://a.com')", (client,))
        c.execute("INSERT INTO facts (client_id, claim, quote, source_url, created_at) VALUES "
                  "(%s, 'Is in 14 countries', 'It sells in 14 countries', 'https://b.com', now() + interval '1 second')", (client,))
    monkeypatch.setattr(agents, "check_all", lambda pairs, brief: [
        ("unsupported", "no") if text in refuse else ("supported", "yes") for text, *_ in pairs])
    monkeypatch.setattr(agents, "review", notes if callable(notes) else lambda body, brief: list(notes))
    ask = fake(*[reply("tool_use", *[call("submit_draft", sentences=d) for d in turn]) if isinstance(turn, tuple)
                 else reply("tool_use", call("submit_draft", sentences=turn)) for turn in drafts], reply("end_turn"))
    run = agents.start_run(client, "writer")
    agents.write(run, client, camp, "Acme", "sales", "x", "x", "x", ask=ask)
    with conn() as c:
        assert c.execute("SELECT status, error FROM agent_runs WHERE id = %s", (run,)).fetchone() == ends
        posts = c.execute("SELECT body, status, editor_notes FROM posts WHERE client_id = %s", (client,)).fetchall()
    assert "F1: Has 2,500 stores" in ask.seen[0][0]["content"]
    return posts, [seen[-1]["content"][0]["content"] for seen in ask.seen[1:]]


GOOD = [sentence("We run 2,500 stores.", "F1"), sentence("We sell in 14 countries.", "F2")]


def test_writer_fixes_what_the_fact_checker_refuses(brief, monkeypatch):
    bad = "We are the best in the world."
    posts, answers = run_writer(brief, monkeypatch, GOOD + [sentence(bad)], GOOD, refuse=[bad])
    assert posts == [("We run 2,500 stores. We sell in 14 countries.", "draft", [])]
    assert bad in answers[0] and "unsupported" in answers[0]


def test_a_post_needs_two_facts_that_exist(brief, monkeypatch):
    posts, answers = run_writer(brief, monkeypatch, [sentence("We sell glasses.", "F9")], GOOD[:1], [sentence("Hello.")],
                                ends=("failed", "no draft passed the checks"))
    assert posts == [] and "F9" in answers[0] and "two facts" in answers[1] and "two facts" in answers[2]


def test_one_run_saves_one_post(brief, monkeypatch):
    posts, answers = run_writer(brief, monkeypatch, (GOOD, GOOD), GOOD)
    assert len(posts) == 1 and "already saved" in answers[1]


def test_a_broken_editor_does_not_block_the_post(brief, monkeypatch):
    def broken(body, brief):
        raise RuntimeError("timed out")
    posts, _ = run_writer(brief, monkeypatch, GOOD, notes=broken)
    assert posts[0][2] == ["the Editor did not run: timed out"]


def test_editor_notes_are_saved_and_do_not_block(brief, monkeypatch):
    posts, _ = run_writer(brief, monkeypatch, GOOD, notes=["voice: too formal"])
    assert posts[0][2] == ["voice: too formal"]


def test_researcher_saves_only_facts_that_pass_every_check(brief, monkeypatch):
    client, _ = brief
    monkeypatch.setattr(agents, "fetch_text", lambda url: "Acme runs 2,500 stores in 14 countries.")
    monkeypatch.setattr(agents, "check", lambda claim, sources, contexts=(): ("unsupported" if "stretched" in claim else "supported", ""))
    url, quote = "https://a.com", "Acme runs 2,500 stores in 14 countries."
    ask = fake(reply("tool_use", call("read_page", url=url)), reply(
        "tool_use", call("save_fact", claim="Acme is good", quote=quote.replace("2,500", "9,000"), source_url=url),
        call("save_fact", claim="Acme is stretched", quote=quote, source_url=url),
        call("save_fact", claim="A rival runs 2,500 stores", quote=quote, source_url=url),
        call("save_fact", claim="Acme is good", quote=quote, source_url=url),
        call("save_fact", claim="Acme is big", quote=quote, source_url=url),
        call("save_fact", claim="Acme is long", quote=quote * 20, source_url=url)), reply("end_turn"))
    agents.research(agents.start_run(client, "researcher"), client, "Acme", "a.com", ask=ask)
    with conn() as c:
        assert c.execute("SELECT claim FROM facts WHERE client_id = %s", (client,)).fetchall() == [("Acme is good",)]
    errors = [r["content"] for r in ask.seen[2][-1]["content"]]
    for text, said in zip(["not on that page", "does not back", "must be about Acme", "saved", "not saved", "too long"], errors):
        assert said.startswith(text) or text in said


def test_no_agent_can_approve_or_publish(brief):
    names = set(agents.researcher_tools(brief[0], "Acme")[1]) | set(agents.writer_tools(None, *brief, "x", {})[1])
    assert names == {"search_wikipedia", "read_page", "save_fact", "submit_draft"}


def test_openai_translation(monkeypatch):
    from openai.types.responses import Response

    from app import llm
    sent = {}
    raw = {"id": "r", "created_at": 0, "model": "m", "object": "response", "parallel_tool_calls": True,
           "tool_choice": "auto", "tools": [], "status": "completed",
           "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
           "output": [{"type": "function_call", "id": "f", "call_id": "c1", "name": "add", "arguments": '{"a": 1}'}]}
    client = NS(responses=NS(create=lambda **kw: sent.update(kw) or Response.model_construct(
        **{**raw, "status": status, "output": Response.model_validate(
            {**raw, "usage": None}).output, "usage": NS(input_tokens=1, output_tokens=1)})))
    monkeypatch.setattr(llm, "_client", lambda: client)
    status = "completed"
    got = llm.ask_model("s", [{"role": "user", "content": "t"}], [])
    assert (got.stop_reason, got.content[0].id, got.content[0].input) == ("tool_use", "c1", {"a": 1})
    llm.ask_model("s", [{"role": "user", "content": "t"}, {"role": "assistant", "content": got.content}, {
        "role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": "bad", "is_error": True}]}], [])
    assert sent["input"][1].call_id == "c1"
    assert sent["input"][2] == {"type": "function_call_output", "call_id": "c1", "output": "ERROR: bad"}
    status = "incomplete"
    assert llm.ask_model("s", [], []).stop_reason == "incomplete"


def test_web_search_needs_a_key_and_its_pages_can_be_quoted(brief, monkeypatch):
    assert "search_web" not in agents.researcher_tools(brief[0], "Acme", "acme.com")[1]
    monkeypatch.setenv("EXA_API_KEY", "k")
    asked = []
    page = {"url": "https://news.com/a", "title": "News", "publishedDate": None, "text": "Acme opened 40 new stores in May."}
    monkeypatch.setattr(agents, "search_exa", lambda query, site=None: asked.append(site) or [page])
    monkeypatch.setattr(agents, "check", lambda claim, sources, contexts=(): ("supported", ""))
    tools = agents.researcher_tools(brief[0], "Acme", "acme.com")[1]
    fact = {"claim": "Acme opened 40 stores", "quote": page["text"], "source_url": page["url"]}
    with pytest.raises(ValueError):
        tools["read_page"](url=page["url"])
    assert page["url"] in tools["search_web"](query="x")
    with pytest.raises(ValueError):
        tools["save_fact"](**fact)
    tools["read_page"](url=page["url"])
    assert tools["save_fact"](**fact) == "saved"
    tools["search_company_site"](query="x")
    assert asked == [None, "acme.com"]


@pytest.mark.parametrize("new, body, note", [
    (["We have 2,500 stores.", "And we are in 14 countries."], "We have 2,500 stores. And we are in 14 countries.", "reworded 2 of 2"),
    (["We have 9,000 stores.", "And we are in 14 countries."], "We run 2,500 stores. And we are in 14 countries.", "reworded 1 of 2"),
    (ValueError("down"), "We run 2,500 stores. We sell in 14 countries.", "did not run: down"),
])
def test_prose_wording_is_used_only_if_it_passes_the_checks(brief, monkeypatch, new, body, note):
    def reword(sentences):
        if isinstance(new, Exception):
            raise new
        return new
    monkeypatch.setenv("SLASHY_API_KEY", "k")
    monkeypatch.setattr(agents, "reword", reword)
    posts, _ = run_writer(brief, monkeypatch, GOOD, refuse=["We have 9,000 stores."])
    assert posts[0][0] == body and note in posts[0][2][0]
