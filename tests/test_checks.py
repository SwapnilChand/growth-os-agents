import pytest

from app.checks import around, quote_on_page, unknown_numbers
from app.web import check_allowed

PAGE = "Acme sells glasses.\n  It opened 2,500 stores   in 14 countries last year."


def test_quote_must_be_on_the_page():
    assert quote_on_page("it opened 2,500 stores in 14 countries", PAGE)
    assert not quote_on_page("it opened 9,000 stores in 14 countries", PAGE)


def test_tiny_quotes_prove_nothing():
    assert not quote_on_page("", PAGE)
    assert not quote_on_page("glasses", PAGE)


def test_planted_wrong_number_is_caught():
    quotes = ["It opened 2,500 stores", "Sales grew 40%"]
    assert unknown_numbers("We run 2500 stores and grew 40%.", quotes) == []
    assert unknown_numbers("We run 3,000 stores and grew 45%.", quotes) == ["3000", "45%"]


def test_agent_can_only_open_allowed_sites():
    check_allowed("https://en.wikipedia.org/wiki/Lenskart")
    for bad in ("http://127.0.0.1:5433", "file:///etc/passwd", "https://en.wikipedia.org.evil.com/",
                "https://en.wikipedia.org@evil.com/", "https://evil.com\\@en.wikipedia.org/wiki/Lenskart",
                "https://en.wikipedia.org:8443/"):
        with pytest.raises(ValueError):
            check_allowed(bad)


def test_fact_checker_asks_once_for_the_whole_post_and_passes_on_the_number_warning(monkeypatch):
    from app import checker
    asked = []

    def fake_model(system, text, schema):
        asked.append(text)
        return {"checks": [{"n": 1, "reasoning": "r", "verdict": "supported"}, {"n": 2, "reasoning": "r", "verdict": "no_claim"}]}
    monkeypatch.setattr(checker, "ask_json", fake_model)
    pairs = [("We run 3,000 stores.", ["It runs 2,500 stores"]), ("Book a call.", [])]
    assert checker.check_all(pairs, "the brief") == [("supported", "r"), ("no_claim", "r")]
    assert len(asked) == 1 and "Warning" in asked[0] and "3000" in asked[0] and "the brief" in asked[0]


def test_fact_checker_fails_loudly_if_a_sentence_gets_no_answer(monkeypatch):
    from app import checker
    monkeypatch.setattr(checker, "ask_json", lambda *a: {"checks": []})
    with pytest.raises(RuntimeError):
        checker.check_all([("We run 2,500 stores.", ["It runs 2,500 stores"])])


def test_editor_passes_only_when_every_rule_is_ok(monkeypatch):
    from app import editor
    answer = {name: {"ok": True, "note": ""} for name in editor.RULES}
    monkeypatch.setattr(editor, "ask_json", lambda *a: answer)
    assert editor.review("post", "brief") == []
    answer["voice"] = {"ok": False, "note": "too formal"}
    assert editor.review("post", "brief") == ["voice: too formal"]


def test_formatting_marks_do_not_hide_a_real_quote():
    page_text = "## Results\n\nRevenue grew **32.5%** to **₹2,845 crore** in the quarter."
    assert quote_on_page("Revenue grew 32.5% to ₹2,845 crore in the quarter.", page_text)
    assert not quote_on_page("Revenue grew 35.5% to ₹2,845 crore in the quarter.", page_text)


def test_the_text_around_a_quote_keeps_its_period():
    text = "# Q2 FY27 results\n" + "x " * 400 + "For the quarter: **Revenue** grew 32.5% to 2,845 crore. Next part."
    context = around("Revenue grew 32.5% to 2,845 crore.", text)
    assert "Q2 FY27" in context and "For the quarter" in context and "Next part" in context
    assert around("Revenue grew 99% to 2,845 crore.", text) == ""
