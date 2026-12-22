import re


def tidy(text):
    """Lowercase, with every run of spaces and line breaks turned into one space."""
    return " ".join(text.lower().split())


def numbers(text):
    """The set of numbers in a text. Commas are dropped, so 2,500 and 2500 are the same."""
    # ponytail: misses numbers written as words ("two thousand") and ignores units (lakh, crore).
    # A person still reviews every draft. Add word and unit handling if evals show slips.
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
