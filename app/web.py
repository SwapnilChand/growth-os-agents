"""Fetch a public web page and return its readable text."""
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlparse

import httpx

ALLOWED_SITES = {"en.wikipedia.org"}
MAX_BYTES = 2_000_000
MAX_CHARS = 20_000
SKIP = {"script", "style", "noscript", "svg", "template"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.skipping = [], 0

    def handle_starttag(self, tag, attrs):
        self.skipping += tag in SKIP

    def handle_endtag(self, tag):
        if tag in SKIP and self.skipping:
            self.skipping -= 1

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    return " ".join(" ".join(parser.parts).split())


def check_allowed(url: str):
    """The agent picks the address, so code decides which sites it may open."""
    # To add a site: check its robots.txt and terms first, then add it here.
    parts = urlparse(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_SITES:
        raise ValueError(f"only these sites can be read: {', '.join(sorted(ALLOWED_SITES))}")


def search_wikipedia(query: str) -> str:
    """Titles, addresses and snippets of the five best matching articles."""
    r = httpx.get("https://en.wikipedia.org/w/api.php", timeout=15, headers={"User-Agent": "research-bot/0.1"},
                  params={"action": "query", "list": "search", "srsearch": query, "srlimit": 5, "format": "json"})
    r.raise_for_status()
    return "\n".join(f"{hit['title']}: https://en.wikipedia.org/wiki/{quote(hit['title'].replace(' ', '_'))} - "
                     f"{html_to_text(hit['snippet'])}" for hit in r.json()["query"]["search"]) or "No results."


def fetch_text(url: str) -> str:
    with httpx.Client(timeout=15, headers={"User-Agent": "research-bot/0.1"}) as http:
        for _ in range(5):
            check_allowed(url)
            with http.stream("GET", url) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers["location"])
                    continue
                r.raise_for_status()
                if "html" not in r.headers.get("content-type", "") and "text/plain" not in r.headers.get("content-type", ""):
                    raise ValueError("this address is not a web page")
                body = b""
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        break
                text = html_to_text(body.decode(r.encoding or "utf-8", errors="replace"))
                if not text:
                    raise ValueError("the page has no readable text")
                return text[:MAX_CHARS]
    raise ValueError("too many redirects")
