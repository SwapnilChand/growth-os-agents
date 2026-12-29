"""Creates one Tally form per campaign. Each post links to it with its own post_id, so a lead can be traced back."""
import os
from html import escape
from uuid import uuid4

import httpx

QUESTIONS = [("Your name", "INPUT_TEXT"), ("Work email", "INPUT_EMAIL"), ("Company", "INPUT_TEXT")]


def _block(kind, group, payload):
    return {"uuid": str(uuid4()), "type": kind, "groupUuid": str(uuid4()), "groupType": group, "payload": payload}


def _post(path, body):
    r = httpx.post(f"https://api.tally.so/{path}", timeout=20, json=body,
                   headers={"Authorization": f"Bearer {os.environ['TALLY_API_KEY']}"})
    r.raise_for_status()
    return r.json()


def create_form(company, offer):
    """Create and open a form, and return its address. With PUBLIC_URL set, its answers are sent to our webhook."""
    blocks = [_block("FORM_TITLE", "TEXT", {"html": escape(f"{company}: {offer}")}),
              _block("HIDDEN_FIELDS", "HIDDEN_FIELDS", {"hiddenFields": [{"uuid": str(uuid4()), "name": "post_id"}]})]
    for question, kind in QUESTIONS:
        blocks += [_block("TITLE", "QUESTION", {"html": question}), _block(kind, kind, {"isRequired": True})]
    form_id = _post("forms", {"status": "PUBLISHED", "blocks": blocks})["id"]
    site = os.environ.get("PUBLIC_URL", "").rstrip("/")
    if site:
        _post("webhooks", {"formId": form_id, "url": f"{site}/webhooks/form", "eventTypes": ["FORM_RESPONSE"],
                           "signingSecret": os.environ["TALLY_SIGNING_SECRET"]})
    return f"https://tally.so/r/{form_id}"
