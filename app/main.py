import base64
import hashlib
import hmac
import json
import os
from contextlib import asynccontextmanager
from html import escape
from typing import Literal
from urllib.parse import urlparse
from uuid import UUID

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from psycopg.errors import ForeignKeyViolation, UniqueViolation
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, field_validator

from app import agents
from app.db import apply_schema, conn
from app.leads import save_lead


@asynccontextmanager
async def lifespan(_):
    apply_schema()
    yield


app = FastAPI(title="Growth OS", lifespan=lifespan,
              description="Researches a company, drafts posts from checked facts, and traces each lead to its post.")


class NewClient(BaseModel):
    name: str = Field(min_length=1, examples=["Lenskart"])
    website: str = Field(examples=["lenskart.com"])

    @field_validator("website")
    @classmethod
    def tidy(cls, v):
        """https://www.Lenskart.com/about -> lenskart.com, so UNIQUE compares like with like."""
        v = v.strip().lower()
        host = (urlparse(v if "://" in v else "//" + v).hostname or "").removeprefix("www.")
        if "." not in host:
            raise ValueError("not a website address")
        return host


class NewCampaign(BaseModel):
    client_id: UUID
    goal: Literal["sales", "hiring", "fundraising", "thought_leadership"]
    audience: str = Field(min_length=1)
    offer: str = Field(min_length=1)
    cta: str = Field(min_length=1, description="Call to action")


class NewPost(BaseModel):
    body: str = Field(min_length=1)


class Created(BaseModel):
    id: UUID


class Funnel(BaseModel):
    posts: int
    leads: int


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/clients", response_model=Created, status_code=201)
def create_client(body: NewClient):
    """Add a company. Its website must be new."""
    try:
        with conn() as c:
            row = c.execute("INSERT INTO clients (name, website) VALUES (%s, %s) RETURNING id",
                            (body.name, body.website)).fetchone()
    except UniqueViolation:
        raise HTTPException(409, "a client with this website already exists")
    return {"id": row[0]}


@app.post("/campaigns", response_model=Created, status_code=201)
def create_campaign(body: NewCampaign):
    """Add a campaign: one goal, for one audience."""
    try:
        with conn() as c:
            row = c.execute("INSERT INTO campaigns (client_id, goal, audience, offer, cta) "
                            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                            (body.client_id, body.goal, body.audience, body.offer, body.cta)).fetchone()
    except ForeignKeyViolation:
        raise HTTPException(404, "no such client")
    return {"id": row[0]}


@app.post("/campaigns/{campaign_id}/posts", response_model=Created, status_code=201)
def create_post(campaign_id: UUID, body: NewPost):
    """Add a post by hand. Its id goes in the form link as post_id."""
    with conn() as c:
        # client_id is copied from the campaign, so the two can never disagree.
        row = c.execute("INSERT INTO posts (client_id, campaign_id, body) "
                        "SELECT client_id, id, %s FROM campaigns WHERE id = %s RETURNING id",
                        (body.body, campaign_id)).fetchone()
    if not row:
        raise HTTPException(404, "no such campaign")
    return {"id": row[0]}


@app.get("/campaigns/{campaign_id}/funnel", response_model=Funnel)
def funnel(campaign_id: UUID):
    """Count a campaign's posts and the leads they brought."""
    with conn() as c:
        posts = c.execute("SELECT count(*) FROM posts WHERE campaign_id = %s", (campaign_id,)).fetchone()[0]
        leads = c.execute("SELECT count(*) FROM leads JOIN posts ON posts.id = leads.post_id "
                          "WHERE posts.campaign_id = %s", (campaign_id,)).fetchone()[0]
    return {"posts": posts, "leads": leads}


# ponytail: agents run inside the web process, so a restart kills a run and leaves it 'running'.
# Move them to a Postgres-backed queue with its own worker before relying on this.
@app.post("/clients/{client_id}/research", response_model=Created, status_code=202)
def start_research(client_id: UUID, tasks: BackgroundTasks):
    """Start the Researcher. It saves only facts that pass every check."""
    with conn() as c:
        client = c.execute("SELECT name, website FROM clients WHERE id = %s", (client_id,)).fetchone()
    if not client:
        raise HTTPException(404, "no such client")
    run_id = agents.start_run(client_id, "researcher")
    tasks.add_task(agents.research, run_id, client_id, *client)
    return {"id": run_id}


@app.post("/campaigns/{campaign_id}/write", response_model=Created, status_code=202)
def start_writing(campaign_id: UUID, tasks: BackgroundTasks):
    """Start the Writer. A draft that passes every check waits for a person."""
    with conn() as c:
        row = c.execute("SELECT clients.id, clients.name, goal, audience, offer, cta FROM campaigns "
                        "JOIN clients ON clients.id = client_id WHERE campaigns.id = %s", (campaign_id,)).fetchone()
    if not row:
        raise HTTPException(404, "no such campaign")
    client_id, *brief = row
    run_id = agents.start_run(client_id, "writer")
    tasks.add_task(agents.write, run_id, client_id, campaign_id, *brief)
    return {"id": run_id}


@app.get("/runs/{run_id}")
def get_run(run_id: UUID):
    """One agent run: status, tokens and full message history."""
    with conn() as c:
        c.row_factory = dict_row
        run = c.execute("SELECT * FROM agent_runs WHERE id = %s", (run_id,)).fetchone()
    if not run:
        raise HTTPException(404, "no such run")
    return run


def read_answers(fields):
    """Tally's fields -> (post id text or None, {question: answer})."""
    post_id, answers = None, {}
    for f in fields:
        value = f.get("value")
        if f.get("type") == "HIDDEN_FIELDS":
            if f.get("label") == "post_id":
                post_id = value
            continue
        if f.get("options") and isinstance(value, list):  # dropdowns send option ids, not text
            text = {o["id"]: o["text"] for o in f["options"]}
            value = ", ".join(text.get(v, str(v)) for v in value)
        answers[f.get("label") or f.get("key")] = value
    return post_id, answers


@app.post("/webhooks/form")
async def form_webhook(request: Request):
    """Receive a Tally form response and save it as a lead, once."""
    raw = await request.body()
    secret = os.environ.get("TALLY_SIGNING_SECRET")
    if secret:
        expected = base64.b64encode(hmac.new(secret.encode(), raw, hashlib.sha256).digest())
        if not hmac.compare_digest(expected, request.headers.get("tally-signature", "").encode()):
            raise HTTPException(401, "bad signature")
    try:
        data = json.loads(raw)["data"]
        submission_id = str(data["submissionId"])
        post_text, answers = read_answers(data["fields"])
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(422, "not a Tally form response")
    try:
        wanted = UUID(str(post_text))
    except ValueError:
        wanted = None
    with conn() as c:
        post = c.execute("SELECT id, client_id FROM posts WHERE id = %s", (wanted,)).fetchone()
        # Unknown post: keep the lead without a post, rather than lose a real person.
        post_id, client_id = post or (None, None)
        new = save_lead(c, submission_id, client_id, post_id, answers)
    return {"new": new}


@app.post("/review/{post_id}/{decision}")
def review(post_id: UUID, decision: Literal["approved", "rejected"]):
    """A person approves or rejects a draft. No agent can call this."""
    with conn() as c:
        done = c.execute("UPDATE posts SET status = %s WHERE id = %s AND status = 'draft'", (decision, post_id)).rowcount
    if not done:
        raise HTTPException(409, "not waiting for review")
    return RedirectResponse("/", status_code=303)


# ponytail: no login, so run this on localhost only. Add sign-in before deploying.
@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def dashboard():
    """Drafts waiting for a person, each sentence with its source."""
    with conn() as c:
        posts = c.execute("SELECT posts.id, name, body, sentences FROM posts JOIN clients ON clients.id = client_id "
                          "WHERE status = 'draft' ORDER BY posts.created_at").fetchall()
        runs = c.execute("SELECT agent_runs.id, name, agent, status, input_tokens, output_tokens, error FROM agent_runs "
                         "JOIN clients ON clients.id = client_id ORDER BY agent_runs.created_at DESC LIMIT 10").fetchall()

    # Drafts and sources come from a model and from the web, so everything is escaped.
    def sources(sentences):
        return "".join(f'<li>{escape(s["text"])}' + "".join(
            f'<blockquote>{escape(f["quote"])} <a href="{escape(f["url"])}" rel="noreferrer">source</a></blockquote>'
            for f in s["facts"]) + "</li>" for s in sentences if s["facts"])

    def button(post_id, decision, label):
        return f'<form method="post" action="/review/{post_id}/{decision}"><button>{label}</button></form>'

    post_html = "".join(f"<article><h2>{escape(name)} (demo draft, not published)</h2><pre>{escape(body)}</pre>"
                        f"<details open><summary>Where the facts come from</summary><ul>{sources(sentences)}</ul></details>"
                        f"{button(i, 'approved', 'Approve')} {button(i, 'rejected', 'Reject')}</article>"
                        for i, name, body, sentences in posts)
    run_html = "".join(f'<li><a href="/runs/{i}">{agent}</a> for {escape(n)}: {status}, {tin} tokens in, {tout} out '
                       f'{escape(err or "")}</li>' for i, n, agent, status, tin, tout, err in runs)
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Growth OS review</title>
<style>body{{font:16px/1.5 system-ui;max-width:46rem;margin:2rem auto;padding:0 1rem}}
form{{display:inline}} pre{{white-space:pre-wrap;font:inherit}} blockquote{{color:#555;margin:.25rem 1rem 1rem}}
article{{border-bottom:1px solid #ccc;padding-bottom:1.5rem}}</style>
<h1>Drafts waiting for review ({len(posts)})</h1>
{post_html or "<p>None</p>"}
<h2>Latest agent runs</h2><ul>{run_html or "<li>None</li>"}</ul></html>"""
