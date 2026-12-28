import json

import pytest

from app import page

BAD = '"><script>alert(1)</script>'
COUNTS = {"facts": 0, "active": 0, "waiting": 0, "approved": 0}
MENU = {"waiting": 0, "company": None, "companies": [{"id": "c1", "name": BAD}]}


def run(**changes):
    return {"id": "r1", "name": "Lenskart", "agent": "writer", "status": "done", "error": None, "messages": [],
            "started": "27 Dec, 15:50", "input_tokens": 1200, "output_tokens": 5} | changes


def post(**changes):
    return {"id": "p1", "name": "Lenskart", "goal": "sales", "audience": "HR heads", "body": "Hi", "status": "draft",
            "editor_notes": [], "sentences": [], "created": "27 Dec, 15:50", "reviewed_by": None, "reviewed": None} | changes


def call(arguments, result=None):
    history = [{"role": "user", "content": "the task"}, {"role": "assistant", "content": [
        {"type": "reasoning", "encrypted_content": "gAAAA"},
        {"type": "function_call", "call_id": "c1", "name": "save_fact", "arguments": arguments}]}]
    if result:
        history.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1"} | result]})
    return history


def test_every_page_escapes_what_a_model_or_the_web_wrote():
    bad_post = post(name=BAD, body=BAD, audience=BAD, editor_notes=[BAD], reviewed_by=BAD,
                    sentences=[{"text": BAD, "facts": [{"quote": BAD, "url": BAD}]}])
    bad_run = run(name=BAD, error=BAD, messages=call(json.dumps({BAD: BAD}), {"content": BAD, "is_error": True}))
    pages = [page.home([bad_run], COUNTS, MENU), page.drafts([bad_post, bad_post | {"status": "approved"}], MENU), page.logs([bad_run], MENU),
             page.log(bad_run, MENU), page.facts([{"name": BAD, "claim": BAD, "quote": BAD, "source_url": BAD}], MENU)]
    for html in pages:
        assert "<script" not in html and "&lt;script" in html


def test_home_says_what_to_do_next():
    assert "Start with research" in page.home([], COUNTS, MENU)
    assert "refreshes every 5 seconds" in page.home([run(status="running")], COUNTS | {"active": 1}, MENU)
    assert "Review the drafts" in page.home([run()], COUNTS | {"facts": 5, "waiting": 1}, MENU)


def test_only_a_waiting_draft_has_buttons():
    assert page.drafts([post()], MENU).count('action="/review/') == 2
    decided = page.drafts([post(status="approved", reviewed_by="asha", reviewed="27 Dec, 16:10")], MENU)
    assert 'action="/review/' not in decided and "Approved by asha, 27 Dec, 16:10" in decided


@pytest.mark.parametrize("arguments, result, shown", [
    ('{"claim": "x"}', {"content": "saved", "is_error": False}, "Done."),
    ('{"claim": "x"}', {"content": "bad quote", "is_error": True}, "Refused."),
    ('{"claim": "x"}', None, "No answer was saved."),
    ('{"claim": "x', None, "unreadable input"),
])
def test_a_log_shows_each_step_and_its_answer(arguments, result, shown):
    html = page.log(run(messages=call(arguments, result)), MENU)
    assert "Turn 1" in html and shown in html and "gAAAA" not in html
