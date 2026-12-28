import json

import pytest

from app import page

BAD = '"><script>alert(1)</script>'
COUNTS = {"facts": 0, "active": 0, "waiting": 0, "approved": 0}


def run(**changes):
    return {"id": "r1", "name": "Lenskart", "agent": "writer", "status": "done", "error": None, "messages": [],
            "started": "27 Dec, 15:50", "input_tokens": 1200, "output_tokens": 5} | changes


def post(**changes):
    return {"id": "p1", "name": "Lenskart", "goal": "sales", "audience": "HR heads", "body": "Hi", "status": "draft",
            "sentences": [], "created": "27 Dec, 15:50"} | changes


def call(arguments, result=None):
    history = [{"role": "user", "content": "the task"}, {"role": "assistant", "content": [
        {"type": "reasoning", "encrypted_content": "gAAAA"},
        {"type": "function_call", "call_id": "c1", "name": "save_fact", "arguments": arguments}]}]
    if result:
        history.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1"} | result]})
    return history


def test_every_page_escapes_what_a_model_or_the_web_wrote():
    bad_post = post(name=BAD, body=BAD, audience=BAD,
                    sentences=[{"text": BAD, "facts": [{"quote": BAD, "url": BAD}]}])
    bad_run = run(name=BAD, error=BAD, messages=call(json.dumps({BAD: BAD}), {"content": BAD, "is_error": True}))
    pages = [page.home([bad_run], COUNTS), page.drafts([bad_post, bad_post | {"status": "approved"}]), page.logs([bad_run], 0),
             page.log(bad_run, 0), page.facts([{"name": BAD, "claim": BAD, "quote": BAD, "source_url": BAD}], 0)]
    for html in pages:
        assert "<script" not in html and "&lt;script" in html


def test_home_says_what_to_do_next():
    assert "Start with research" in page.home([], COUNTS)
    assert "refreshes every 5 seconds" in page.home([run(status="running")], COUNTS | {"active": 1})
    assert "Review the drafts" in page.home([run()], COUNTS | {"facts": 5, "waiting": 1})


def test_only_a_waiting_draft_has_buttons():
    assert page.drafts([post()]).count("<button>") == 2
    decided = page.drafts([post(status="approved")])
    assert "<button>" not in decided and "Approved</span>" in decided


@pytest.mark.parametrize("arguments, result, shown", [
    ('{"claim": "x"}', {"content": "saved", "is_error": False}, "Done."),
    ('{"claim": "x"}', {"content": "bad quote", "is_error": True}, "Refused."),
    ('{"claim": "x"}', None, "No answer was saved."),
    ('{"claim": "x', None, "unreadable input"),
])
def test_a_log_shows_each_step_and_its_answer(arguments, result, shown):
    html = page.log(run(messages=call(arguments, result)), 0)
    assert "Turn 1" in html and shown in html and "gAAAA" not in html
