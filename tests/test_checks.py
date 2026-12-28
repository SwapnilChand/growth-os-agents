import pytest

from app.checks import quote_on_page, unknown_numbers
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
