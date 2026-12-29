import re


def clean(text):
    """Without formatting marks like ** and #, and with every run of spaces turned into one space."""
    return " ".join(re.sub(r"[*#_|`\\]", " ", text).split())


def tidy(text):
    return clean(text).lower()


def around(quote, page_text, size=300):
    """The page's opening and the text on both sides of the quote. They often name the period the quote leaves out."""
    page_text = clean(page_text)
    at = page_text.lower().find(tidy(quote))
    if at < 0:
        return ""
    return f"Page opens: {page_text[:size]} ... Near the quote: {page_text[max(0, at - size):at + len(quote) + size]}"


def one_person(text):
    """Words that sound like one person. The post goes on a company page, so it must say we and us."""
    return re.findall(r"\b(?:I|[Mm]e|[Mm]y|[Mm]ine|[Mm]yself|DMs?|dm)\b", text)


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
