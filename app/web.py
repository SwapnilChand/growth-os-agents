"""Search the web, and fetch public pages as readable text."""
import os
import time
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
    parts = urlparse(url)
    if parts.scheme != "https" or parts.netloc not in ALLOWED_SITES:
        raise ValueError(f"only these sites can be read: {', '.join(sorted(ALLOWED_SITES))}")


def search_wikipedia(query: str) -> str:
    """Titles, addresses and snippets of the five best matching articles."""
    r = httpx.get("https://en.wikipedia.org/w/api.php", timeout=15, headers={"User-Agent": "research-bot/0.1"},
                  params={"action": "query", "list": "search", "srsearch": query, "srlimit": 5, "format": "json"})
    r.raise_for_status()
    return "\n".join(f"{hit['title']}: https://en.wikipedia.org/wiki/{quote(hit['title'].replace(' ', '_'))} - "
                     f"{html_to_text(hit['snippet'])}" for hit in r.json()["query"]["search"]) or "No results."


def search_exa(query: str, site: str | None = None) -> list[dict]:
    """Up to five pages, each with its url, title, publishedDate and text. Exa opens the sites, our server never does."""
    body = {"query": query, "numResults": 5, "contents": {"text": {"maxCharacters": MAX_CHARS}}}
    if site:
        body["includeDomains"] = [site]
    for last_try in (False, True):
        try:
            r = httpx.post("https://api.exa.ai/search", timeout=30, headers={"x-api-key": os.environ["EXA_API_KEY"]}, json=body)
            r.raise_for_status()
            break
        except httpx.HTTPError as e:
            # Try again only if it may work the second time. A wrong key or a bad request fails the same way again.
            brief = isinstance(e, httpx.TransportError) or e.response.status_code == 429 or e.response.status_code >= 500
            if last_try or not brief:
                raise
            time.sleep(1)
    return [p for p in r.json()["results"] if p.get("text") and p["url"].startswith("https://")]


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
