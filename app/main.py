import base64
import hashlib
import hmac
import json
import os
import secrets
from contextlib import asynccontextmanager
from typing import Literal
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from psycopg.errors import ForeignKeyViolation, UniqueViolation
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, ValidationError, field_validator

from app import page, tally, worker
from app.db import apply_schema, conn
from app.leads import save_lead


@asynccontextmanager
async def lifespan(_):
    apply_schema()
    yield


app = FastAPI(title="Growth OS", lifespan=lifespan,
              description="Researches a company, drafts posts from checked facts, and traces each lead to its post.")


def reviewer(request: Request, login: HTTPBasicCredentials = Depends(HTTPBasic())) -> str:
    """Who is asking. REVIEWERS in .env lists name:password pairs, separated by commas."""
    pairs = (pair.strip().partition(":") for pair in os.environ.get("REVIEWERS", "").split(","))
    passwords = {name: password for name, _, password in pairs if name and password}
    known = passwords.get(login.username, "")
    # Passwords are plain text in .env, fine for a few reviewers. Use hashes or single sign-on beyond that.
    if not known or not secrets.compare_digest(login.password.encode(), known.encode()):
        raise HTTPException(401, "sign in to continue", headers={"WWW-Authenticate": "Basic"})
    # A browser sends the saved password with every request, even one that another site triggers.
    # Sec-Fetch-Site says where a request came from. Browsers that leave it out still send Origin.
    site, origin = request.headers.get("sec-fetch-site"), request.headers.get("origin")
    foreign = site not in ("same-origin", "none") if site else bool(origin) and urlparse(origin).netloc != request.headers.get("host")
    if request.method != "GET" and foreign:
        raise HTTPException(403, "this request came from another site")
    return login.username


private = APIRouter(dependencies=[Depends(reviewer)])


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
    goal: Literal["sales", "fundraising", "thought_leadership"]
    audience: str = Field(min_length=1)
    offer: str = Field(min_length=1)
    cta: str = Field(min_length=1, description="Call to action, such as: Fill in the form to book a day")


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


@private.post("/clients", response_model=Created, status_code=201)
def create_client(body: NewClient):
    """Add a company. Its website must be new."""
    try:
        with conn() as c:
            row = c.execute("INSERT INTO clients (name, website) VALUES (%s, %s) RETURNING id",
                            (body.name, body.website)).fetchone()
    except UniqueViolation:
        raise HTTPException(409, "a client with this website already exists")
    return {"id": row[0]}


@private.post("/campaigns", response_model=Created, status_code=201)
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


@private.post("/campaigns/{campaign_id}/posts", response_model=Created, status_code=201)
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


@private.get("/campaigns/{campaign_id}/funnel", response_model=Funnel)
def funnel(campaign_id: UUID):
    """Count a campaign's posts and the leads they brought."""
    with conn() as c:
        posts = c.execute("SELECT count(*) FROM posts WHERE campaign_id = %s", (campaign_id,)).fetchone()[0]
        leads = c.execute("SELECT count(*) FROM leads JOIN posts ON posts.id = leads.post_id "
                          "WHERE posts.campaign_id = %s", (campaign_id,)).fetchone()[0]
    return {"posts": posts, "leads": leads}


@private.post("/clients/{client_id}/research", response_model=Created, status_code=202)
def start_research(client_id: UUID):
    """Queue the Researcher. It saves only facts that pass every check."""
    with conn() as c:
        client = c.execute("SELECT name, website FROM clients WHERE id = %s", (client_id,)).fetchone()
    if not client:
        raise HTTPException(404, "no such client")
    return {"id": worker.enqueue(client_id, "researcher", client_id, *client)}


@private.post("/campaigns/{campaign_id}/write", response_model=Created, status_code=202)
def start_writing(campaign_id: UUID):
    """Queue the Writer. A draft that passes every check waits for a person."""
    with conn() as c:
        row = c.execute("SELECT clients.id, clients.name, goal, audience, offer, cta FROM campaigns "
                        "JOIN clients ON clients.id = client_id WHERE campaigns.id = %s", (campaign_id,)).fetchone()
        if not row:
            raise HTTPException(404, "no such campaign")
        client_id, *brief = row
        if not c.execute("SELECT 1 FROM facts WHERE client_id = %s LIMIT 1", (client_id,)).fetchone():
            raise HTTPException(409, "no checked facts yet: research this company first")
    return {"id": worker.enqueue(client_id, "writer", client_id, campaign_id, *brief)}


@private.get("/runs/{run_id}")
def get_run(run_id: UUID):
    """One agent run: status, tokens and full message history. It is 'queued' until a worker takes it."""
    with conn() as c:
        c.row_factory = dict_row
        run = c.execute("SELECT agent_runs.*, EXISTS (SELECT 1 FROM jobs WHERE run_id = agent_runs.id "
                        "AND lease_until IS NULL) AS waiting FROM agent_runs WHERE id = %s", (run_id,)).fetchone()
    if not run:
        raise HTTPException(404, "no such run")
    if run.pop("waiting"):
        run["status"] = "queued"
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
        if f.get("options") and isinstance(value, list):
            text = {o["id"]: o["text"] for o in f["options"]}
            value = ", ".join(text.get(v, str(v)) for v in value)
        answers[f.get("label") or f.get("key")] = value
    return post_id, answers


@app.post("/webhooks/form")
async def form_webhook(request: Request):
    """Receive a Tally form response and save it as a lead, once."""
    raw = await request.body()
    secret = os.environ.get("TALLY_SIGNING_SECRET")
    if not secret:
        raise HTTPException(503, "set TALLY_SIGNING_SECRET before accepting forms")
    expected = base64.b64encode(hmac.new(secret.encode(), raw, hashlib.sha256).digest())
    if not hmac.compare_digest(expected, request.headers.get("tally-signature", "").encode()):
        raise HTTPException(401, "bad signature")
    try:
        if b"\\u0000" in raw:
            raise ValueError("Postgres cannot store this character")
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


def form_link(post_id):
    """The post's own link to its campaign's form, or None if it needs no form. Creates the form the first time."""
    with conn() as c:
        row = c.execute("SELECT campaigns.id, form_url, goal, offer, name FROM posts JOIN campaigns ON campaigns.id = campaign_id "
                        "JOIN clients ON clients.id = posts.client_id WHERE posts.id = %s AND status = 'draft'", (post_id,)).fetchone()
        if not row or row[2] == "thought_leadership" or not os.environ.get("TALLY_API_KEY"):
            return None
        campaign_id, url, _, offer, company = row
        if not url:
            try:
                url = tally.create_form(company, offer)
            except (httpx.HTTPError, KeyError):
                raise HTTPException(502, "could not create the Tally form, so the post is still a draft. Try again")
            c.execute("UPDATE campaigns SET form_url = %s WHERE id = %s", (url, campaign_id))
    return f"{url}?post_id={post_id}"


@private.post("/review/{post_id}/{decision}")
def review(post_id: UUID, decision: Literal["approved", "rejected"], company: UUID | None = None, who: str = Depends(reviewer)):
    """A signed-in person approves or rejects a draft, and we record who. No agent can call this.
    An approved post gets its form link."""
    link = form_link(post_id) if decision == "approved" else None
    with conn() as c:
        done = c.execute("UPDATE posts SET status = %s, reviewed_by = %s, reviewed_at = now(), body = body || %s "
                         "WHERE id = %s AND status = 'draft'", (decision, who, f"\n\n{link}" if link else "", post_id)).rowcount
    if not done:
        raise HTTPException(409, "not waiting for review")
    return RedirectResponse(f"/drafts?company={company}" if company else "/drafts", status_code=303)


RUNS = """SELECT agent_runs.id, name, agent, messages, input_tokens, output_tokens, error,
to_char(agent_runs.created_at, 'DD Mon, HH24:MI') AS started,
CASE WHEN EXISTS (SELECT 1 FROM jobs WHERE run_id = agent_runs.id AND lease_until IS NULL) THEN 'queued' ELSE status END AS status
FROM agent_runs JOIN clients ON clients.id = client_id """


def rows(sql, *args):
    with conn() as c:
        c.row_factory = dict_row
        return c.execute(sql, args).fetchall()


def chosen(company: str = "") -> UUID | None:
    """The company picked in the sidebar, or None for all of them."""
    try:
        found = rows("SELECT id FROM clients WHERE id = %s", UUID(company))
    except ValueError:
        return None
    return found[0]["id"] if found else None


def menu(company=None):
    """What the sidebar shows on every page."""
    return {"company": company, "companies": rows("SELECT id, name FROM clients ORDER BY lower(name), created_at"),
            "waiting": rows("SELECT count(*) AS n FROM posts WHERE status = 'draft' AND client_id = coalesce(%s, client_id)",
                            company)[0]["n"]}


@private.get("/", response_class=HTMLResponse, include_in_schema=False)
def home_page(company: UUID | None = Depends(chosen)):
    counts = rows("SELECT (SELECT count(*) FROM facts WHERE client_id = coalesce(%s, client_id)) AS facts, "
                  "(SELECT count(*) FROM agent_runs WHERE status = 'running' AND client_id = coalesce(%s, client_id)) AS active, "
                  "(SELECT count(*) FROM posts WHERE status = 'approved' AND client_id = coalesce(%s, client_id)) AS approved",
                  company, company, company)[0]
    side = menu(company)
    return page.home(rows(RUNS + "WHERE client_id = coalesce(%s, client_id) ORDER BY agent_runs.created_at DESC LIMIT 5", company),
                     counts | {"waiting": side["waiting"]}, side)


def show_companies(company=None, problem="", name="", website="", status_code=200):
    found = rows("SELECT co.id, co.name, co.website, (SELECT count(*) FROM facts WHERE client_id = co.id) AS facts, "
                 "last.id AS run_id, last.status FROM clients AS co LEFT JOIN LATERAL ("
                 + RUNS + "WHERE client_id = co.id AND agent = 'researcher' ORDER BY agent_runs.created_at DESC LIMIT 1"
                 ") AS last ON true ORDER BY co.created_at DESC LIMIT 200")
    return HTMLResponse(page.companies(found, menu(company), problem, name, website), status_code)


@private.get("/companies", response_class=HTMLResponse, include_in_schema=False)
def companies_page(company: UUID | None = Depends(chosen)):
    return show_companies(company)


@private.post("/companies", include_in_schema=False)
async def add_company(request: Request):
    form = parse_qs((await request.body()).decode(errors="replace"))
    name, website = (form.get(field, [""])[0].strip() for field in ("name", "website"))
    try:
        client = create_client(NewClient(name=name, website=website))
    except ValidationError:
        return show_companies(None, "Enter a company name and a website, such as lenskart.com.", name, website, 422)
    except HTTPException:
        return show_companies(None, "A company with this website is already in the list below.", name, website, 409)
    return research_company(client["id"])


@private.post("/companies/{client_id}/research", include_in_schema=False)
def research_company(client_id: UUID):
    return RedirectResponse(f"/logs/{start_research(client_id)['id']}?company={client_id}", status_code=303)


def show_campaigns(company=None, problem="", typed=None, status_code=200):
    found = rows("SELECT ca.*, name, (SELECT count(*) FROM facts WHERE client_id = ca.client_id) AS facts, "
                 "(SELECT count(*) FROM posts WHERE campaign_id = ca.id) AS posts, "
                 "(SELECT count(*) FROM leads JOIN posts ON posts.id = post_id WHERE campaign_id = ca.id) AS leads, "
                 "(SELECT run_id FROM jobs JOIN agent_runs ON agent_runs.id = run_id WHERE agent = 'writer' AND status = 'running' "
                 "AND args->>1 = ca.id::text LIMIT 1) AS writing "
                 "FROM campaigns AS ca JOIN clients ON clients.id = ca.client_id WHERE ca.client_id = coalesce(%s, ca.client_id) "
                 "ORDER BY ca.created_at DESC LIMIT 200", company)
    return HTMLResponse(page.campaigns(found, menu(company), problem, typed), status_code)


@private.get("/campaigns", response_class=HTMLResponse, include_in_schema=False)
def campaigns_page(company: UUID | None = Depends(chosen)):
    return show_campaigns(company)


@private.post("/campaigns/new", include_in_schema=False)
async def add_campaign(request: Request):
    form = parse_qs((await request.body()).decode(errors="replace"))
    typed = {field: form.get(field, [""])[0].strip() for field in ("client_id", "goal", "audience", "offer", "cta")}
    try:
        create_campaign(NewCampaign(**typed))
    except (ValidationError, HTTPException):
        return show_campaigns(None, "Choose a company and fill in every field.", typed, 422)
    return RedirectResponse(f"/campaigns?company={typed['client_id']}", status_code=303)


@private.post("/campaigns/{campaign_id}/draft", include_in_schema=False)
def draft_post(campaign_id: UUID):
    run = start_writing(campaign_id)["id"]
    company = rows("SELECT client_id FROM campaigns WHERE id = %s", campaign_id)[0]["client_id"]
    return RedirectResponse(f"/logs/{run}?company={company}", status_code=303)


# These lists show the newest rows only. Add page numbers when people need older ones.
@private.get("/drafts", response_class=HTMLResponse, include_in_schema=False)
def drafts_page(company: UUID | None = Depends(chosen)):
    return page.drafts(rows("SELECT posts.id, name, goal, audience, body, sentences, editor_notes, status, reviewed_by, "
                            "to_char(posts.created_at, 'DD Mon, HH24:MI') AS created, to_char(reviewed_at, 'DD Mon, HH24:MI') AS reviewed "
                            "FROM posts JOIN clients ON clients.id = posts.client_id JOIN campaigns ON campaigns.id = campaign_id "
                            "WHERE posts.client_id = coalesce(%s, posts.client_id) "
                            "ORDER BY status = 'draft' DESC, posts.created_at DESC LIMIT 200", company), menu(company))


@private.get("/facts", response_class=HTMLResponse, include_in_schema=False)
def facts_page(company: UUID | None = Depends(chosen)):
    return page.facts(rows("SELECT name, claim, quote, source_url FROM facts JOIN clients ON clients.id = client_id "
                           "WHERE client_id = coalesce(%s, client_id) ORDER BY facts.created_at DESC LIMIT 200", company), menu(company))


@private.get("/logs", response_class=HTMLResponse, include_in_schema=False)
def logs_page(company: UUID | None = Depends(chosen)):
    return page.logs(rows(RUNS + "WHERE client_id = coalesce(%s, client_id) ORDER BY agent_runs.created_at DESC LIMIT 100", company), menu(company))


@private.get("/logs/{run_id}", response_class=HTMLResponse, include_in_schema=False)
def log_page(run_id: UUID, company: UUID | None = Depends(chosen)):
    found = rows(RUNS + "WHERE agent_runs.id = %s", run_id)
    if not found:
        raise HTTPException(404, "no such run")
    return page.log(found[0], menu(company))


@private.get("/guide", response_class=HTMLResponse, include_in_schema=False)
def guide_page(company: UUID | None = Depends(chosen)):
    return page.guide(menu(company))


app.include_router(private)
