import re


def tidy(text):
    """Lowercase, without formatting marks like ** and #, and with every run of spaces turned into one space."""
    return " ".join(re.sub(r"[*#_|`\\]", " ", text.lower()).split())


def numbers(text):
    """The set of numbers in a text. Commas are dropped, so 2,500 and 2500 are the same."""
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?%?", text)}


def quote_on_page(quote, page_text):
    """True if the quote really appears in the page text."""
    quote = tidy(quote)
    if len(quote) < 20:  # a tiny quote like "glasses" is on many pages and proves nothing
        return False
    return quote in tidy(page_text)


def unknown_numbers(draft, quotes):
    """Sorted list of numbers in the draft that appear in none of the quotes."""
    allowed = numbers(" ".join(quotes))
    return sorted(numbers(draft) - allowed)
