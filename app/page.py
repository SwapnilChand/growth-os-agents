"""The review pages. They only turn rows into HTML; main.py reads the database.

Drafts, facts, logs and errors come from a model or the web, so every value is escaped.
"""
import json
from html import escape

STATUS = {
    "queued": "Waiting for the worker to pick it up. If it stays here, the worker is not running.",
    "running": "The agent is working. This usually takes about a minute.",
    "done": "The agent finished.",
    "step_limit": "The agent used all 8 of its turns and was stopped. Anything it saved before that is kept.",
    "failed": "The run stopped with the error below. Nothing was published.",
}

TERMS = {
    "Growth OS": "This system. It takes a company, finds facts about it, drafts posts for its LinkedIn page, and records which post each lead came from.",
    "Agent": "An AI model that is given a goal and a few tools, and chooses its own next step. It gets at most 8 turns.",
    "Researcher": "The agent that searches the web, reads pages about the company and saves facts.",
    "Writer": "The agent that turns checked facts and a campaign into a draft post.",
    "Fact checker": "A separate AI call that compares each sentence with its sources. A draft with an unsupported sentence is sent back to the Writer.",
    "Editor": "A separate AI call that judges how a draft reads. It only leaves notes for you.",
    "Fact": "One claim about the company, saved with the exact quote and page it came from.",
    "Campaign": "What a post is for: the goal, the audience, the offer, and the action the reader should take.",
    "Draft": "A post that passed the fact check and is waiting for a person to decide.",
    "Run": "One attempt by one agent to do one task.",
    "Worker": "The program that takes queued runs and carries them out.",
    "Lead": "A person who filled in the form linked from a post.",
}

PAGES = {"/": "Home", "/companies": "Companies", "/campaigns": "Campaigns", "/drafts": "Drafts", "/facts": "Facts", "/logs": "Logs", "/guide": "Guide"}

TOOLS = {
    "search_web": "Searched the web",
    "search_company_site": "Searched the company's site",
    "search_wikipedia": "Searched Wikipedia",
    "read_page": "Read a page",
    "save_fact": "Tried to save a fact",
    "submit_draft": "Submitted a draft",
}

CSS = """
:root{color-scheme:light dark;--line:#8885;--soft:#8882;--quiet:light-dark(#555,#aaa);--link:light-dark(#0b57d0,#8ab4f8);
--good:light-dark(#146c2e,#7fd99a);--bad:light-dark(#b3261e,#ff9d94)}
*{box-sizing:border-box} body{font:16px/1.5 system-ui;margin:0;display:grid;grid-template-columns:14rem minmax(0,1fr);min-height:100vh} a{color:var(--link)}
nav{border-right:1px solid var(--line);background:var(--soft);padding:1.25rem .75rem;position:sticky;top:0;height:100vh;overflow-y:auto} nav strong{display:block;padding:0 .75rem .75rem;font-size:1.1rem}
nav a{display:flex;justify-content:space-between;padding:.45rem .75rem;border-radius:.5rem;color:inherit;text-decoration:none}
nav a:hover,nav a[aria-current]{background:var(--soft)} nav a[aria-current]{font-weight:600}
main{padding:1.5rem 2rem 4rem;width:100%;max-width:62rem;margin:0 auto}
h1{font-size:1.5rem;margin:0 0 .5rem} h2{font-size:1.15rem;margin:2rem 0 .5rem}
.quiet,blockquote{color:var(--quiet)} .quiet{font-size:.9rem} .good{color:var(--good)} .bad{color:var(--bad)}
.card{border:1px solid var(--line);border-radius:.5rem;padding:.75rem 1rem;margin:.75rem 0} .latest{padding:1rem 1.25rem} .latest b{font-size:1.2rem}
.steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(10rem,1fr));gap:.75rem;padding:0;list-style:none} .steps .card{margin:0} .steps b{display:block;font-size:1.4rem}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;margin:.5rem 0} blockquote{margin:.25rem 0 .75rem 1rem} summary{cursor:pointer}
.info{display:inline-block;font-size:1rem;font-weight:400;vertical-align:top} .info summary{list-style:none;color:var(--link)}
.info summary::-webkit-details-marker{display:none} .info p{margin:.25rem 0;font-size:.9rem;max-width:40rem}
.scroll{overflow-x:auto} table{border-collapse:collapse;width:100%;font-size:.9rem}
th,td{text-align:left;vertical-align:top;padding:.5rem;border-bottom:1px solid var(--line)}
.num{text-align:right;font-variant-numeric:tabular-nums} .status{background:var(--soft);border-radius:.25rem;padding:.1rem .4rem;white-space:nowrap}
dt{font-weight:600} dd{margin:0 0 .75rem}
.row{display:grid;grid-template-columns:minmax(0,1fr) 12rem;gap:.75rem;border-bottom:1px solid var(--line);font-size:.9rem}
.row summary,.cols{display:grid;grid-template-columns:7rem 6rem minmax(0,1fr) 7rem;gap:.75rem;padding:.65rem .5rem} .row summary:hover,.row [open] summary{background:var(--soft)}
.head{font-weight:600} .actions{padding:.4rem 0} .head .actions{padding:.65rem 0} .open{padding:.25rem .5rem 1.25rem} .open pre{font-size:1rem;max-width:40rem}
h3{font-size:.95rem;margin:1.25rem 0 .25rem} .pair td{width:50%} .notes td:first-child{width:7rem}
form{display:inline} button,input,select{font:inherit;padding:.25rem .75rem} button{cursor:pointer}
.pick{display:block;padding:0 .75rem 1rem} .pick label{font-size:.9rem} .pick select{font:inherit;width:100%;padding:.25rem}
.add{display:flex;flex-wrap:wrap;gap:.75rem;align-items:end} .add label{font-size:.9rem} .add input,.add select{display:block} .add .wide{flex:1 1 20rem} .wide input{width:100%}
@media(max-width:45rem){body{display:block} nav{display:flex;flex-wrap:wrap;position:static;height:auto;border:0;border-bottom:1px solid var(--line);padding:.5rem} nav strong{width:100%;padding:.25rem .75rem} nav a{gap:.4rem} .pick{width:100%;padding:.25rem .75rem .5rem} main{padding:1rem} .row{grid-template-columns:1fr;gap:0} .row summary,.cols{grid-template-columns:1fr 1fr} .head{display:none} .actions{padding:0 .5rem .65rem}}
"""


def info(about, text):
    """An info icon that opens on click, by keyboard and on a phone."""
    return f'<details class="info"><summary aria-label="About {about}" title="About {about}">ⓘ</summary><p>{text}</p></details>'


def _to(path, menu):
    """A link that keeps the chosen company."""
    return f'{path}?company={menu["company"]}' if menu["company"] else path


def _layout(path, menu, body, refresh=False):
    """The frame every page shares. menu: drafts waiting, all companies, and the chosen company's id or None."""
    waiting = menu["waiting"]
    links = "".join(f'<a href="{_to(to, menu)}"{" aria-current=page" if to == path else ""}>{name}'
                    f'{f"<span>{waiting}</span>" if to == "/drafts" and waiting else ""}</a>' for to, name in PAGES.items())
    options = "".join(f'<option value="{c["id"]}"{" selected" if c["id"] == menu["company"] else ""}>{escape(c["name"])}</option>'
                      for c in menu["companies"])
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
{'<meta http-equiv="refresh" content="5">' if refresh else ""}<title>{PAGES[path]} - Growth OS</title><style>{CSS}</style>
<nav aria-label="Main"><strong>Growth OS</strong><form class="pick" action="{path}"><label for="company">Company</label>
<select id="company" name="company" onchange="this.form.submit()"><option value="">All companies</option>{options}</select>
<noscript><button>Show</button></noscript></form>{links}<a href="/docs">API</a></nav><main>{body}</main></html>"""


def _status(run):
    return f'<span class="status">{run["status"].replace("_", " ")}</span>'


def _error(run):
    return f'<div class="bad">{escape(run["error"])}</div>' if run["error"] else ""


def _runs(runs, menu):
    rows = "".join(f"""<tr><td>{run["started"]}</td><td>{escape(run["agent"].capitalize())}</td><td>{escape(run["name"])}</td>
<td>{_status(run)}{_error(run)}</td><td class="num">{run["input_tokens"]:,}</td><td class="num">{run["output_tokens"]:,}</td>
<td><a href="{_to("/logs/" + str(run["id"]), menu)}">Open log</a></td></tr>""" for run in runs)
    return f"""<div class="scroll"><table><tr><th>Started</th><th>Agent</th><th>Company</th><th>Status</th><th class="num">Tokens in</th>
<th class="num">Tokens out</th><th>Log</th></tr>{rows or '<tr><td colspan="7">None yet.</td></tr>'}</table></div>"""


def _next_step(counts, menu):
    if counts["active"]:
        return "An agent is at work. This page refreshes every 5 seconds until it finishes."
    if counts["waiting"]:
        return f'<a href="{_to("/drafts", menu)}">Review the drafts</a>: read each one, check its sources, then approve or reject it.'
    if not counts["facts"]:
        return f'Start with research on the <a href="{_to("/companies", menu)}">Companies page</a>.'
    return f'Facts are ready. Add a campaign on the <a href="{_to("/campaigns", menu)}">Campaigns page</a>, then click Write a post.'


def home(runs, counts, menu):
    """runs: newest first. counts: facts, active runs, drafts waiting, approved posts."""
    latest = "<p>No agent has run yet.</p>"
    if runs:
        run = runs[0]
        latest = (f'<b>{escape(run["agent"].capitalize())} for {escape(run["name"])}</b> {_status(run)}'
                  f'<div>{STATUS[run["status"]]}</div>{_error(run)}'
                  f'<div class="quiet">Started {run["started"]}. <a href="{_to("/logs/" + str(run["id"]), menu)}">See what it did</a></div>')
    return _layout("/", menu, f"""<h1>Home</h1>
<p>AI agents research a company and draft LinkedIn posts from checked facts. A person approves or rejects every draft.</p>
<h2>Latest agent run</h2><div class="card latest">{latest}</div>
<p><strong>Next:</strong> {_next_step(counts, menu)}</p>
<h2>Overview</h2><ol class="steps">
<li class="card">1. Research<b>{counts["facts"]}</b>checked facts {info("research", "The Researcher searches the web and reads pages. A fact is saved only if its quote is really on the page, it names the company, and a separate AI call agrees that the quote supports it.")}</li>
<li class="card">2. Agents at work<b>{counts["active"]}</b>queued or running {info("agents at work", "The server puts each run in a queue in the database. A separate worker program takes it from there, so restarting the server does not stop an agent.")}</li>
<li class="card">3. Your review<b>{counts["waiting"]}</b>drafts waiting {info("your review", "The Writer can only submit a draft. Code refuses it until the Fact checker accepts every sentence. No agent is able to approve a post.")}</li>
<li class="card">4. Approved<b>{counts["approved"]}</b>posts {info("approved posts", "The name of the reviewer and the time are saved with each decision. Nothing is posted to LinkedIn.")}</li>
</ol>
<h2>Recent agent runs {info("agent runs", "One row for each time an agent ran. Tokens are the pieces of text the AI model reads (in) and writes (out), and they decide the cost. Calls made by the Fact checker and the Editor are not counted here yet.")}</h2>
{_runs(runs, menu)}""", refresh=counts["active"] > 0)


def _draft(post, menu):
    """One row. Clicking it opens the post, its sources and the Editor's notes."""
    used = [s for s in post["sentences"] if s["facts"]]
    sources = "".join(f'<tr><td>{escape(s["text"])}</td><td>' + "".join(
        f'<div>“{escape(f["quote"])}” <a href="{escape(f["url"])}" rel="noreferrer">source</a></div>' for f in s["facts"])
        + "</td></tr>" for s in used)
    notes = "".join(f"<tr><td>{escape(rule.capitalize())}</td><td>{escape(note)}</td></tr>"
                    for rule, _, note in (n.partition(": ") for n in post["editor_notes"]))

    def button(decision, label):
        return f'<form method="post" action="{_to("/review/" + str(post["id"]) + "/" + decision, menu)}"><button>{label}</button></form>'

    if post["status"] == "draft":
        end = f'{button("approved", "Approve")} {button("rejected", "Reject")}'
    else:
        when = f', {post["reviewed"]}' if post["reviewed"] else ""
        end = f'<span class="quiet">{post["status"].capitalize()} by {escape(post["reviewed_by"] or "unknown")}{when}</span>'
    return f"""<div class="row"><details><summary><span>{escape(post["name"])}</span><span>{post["goal"].replace("_", " ").capitalize()}</span>
<span>{escape(post["audience"])}</span><span class="quiet">{post["created"]}</span></summary>
<div class="open"><h3>Post</h3><pre>{escape(post["body"])}</pre>
<h3>Where the facts come from</h3>{f'<table class="pair"><tr><th>In the post</th><th>On the source page</th></tr>{sources}</table>' if used else '<p class="quiet">This post uses no facts.</p>'}
<h3>Editor's notes</h3><p class="quiet">Advice on the writing from a separate AI call. It never blocks a draft.</p>
{f'<table class="notes"><tr><th>Rule</th><th>What to change</th></tr>{notes}</table>' if notes else '<p>Nothing to change.</p>'}</div></details>
<div class="actions">{end}</div></div>"""


HEAD = """<div class="row head"><div class="cols"><span>Company</span><span>Goal</span><span>Audience</span><span>Written</span></div>
<div class="actions">Decision</div></div>"""


def drafts(posts, menu):
    """posts: every post, newest first. The ones waiting for a decision are listed first."""
    waiting = [p for p in posts if p["status"] == "draft"]
    decided = [p for p in posts if p["status"] != "draft"]
    return _layout("/drafts", menu, f"""<h1>Drafts</h1>
<p>Every draft here passed the fact check. Click a row to read the post, its sources and the Editor's notes.</p>
<h2>Waiting for your decision ({len(waiting)})</h2>{HEAD + "".join(_draft(p, menu) for p in waiting) if waiting else '<p class="quiet">None right now.</p>'}
<h2>Already decided ({len(decided)})</h2>{HEAD + "".join(_draft(p, menu) for p in decided) if decided else '<p class="quiet">None yet.</p>'}""")


def companies(rows, menu, problem="", name="", website=""):
    def last(c):
        if not c["run_id"]:
            return "Not started"
        return f'{_status(c)} <a href="/logs/{c["run_id"]}?company={c["id"]}">Open log</a>'

    def again(c):
        if c["status"] in ("queued", "running"):
            return ""
        label = "Research again" if c["run_id"] else "Start research"
        return f'<form method="post" action="/companies/{c["id"]}/research"><button>{label}</button></form>'

    items = "".join(f"""<tr><td><a href="/?company={c["id"]}">{escape(c["name"])}</a></td><td>{escape(c["website"])}</td><td class="num">{c["facts"]}</td>
<td>{last(c)}</td><td>{again(c)}</td></tr>""" for c in rows)
    return _layout("/companies", menu, f"""<h1>Companies</h1>
<p>Add a company and the Researcher starts collecting facts about it. This takes about a minute.</p>
{f'<p class="bad" role="alert">{escape(problem)}</p>' if problem else ""}
<form class="add" method="post" action="/companies"><label>Company name<input name="name" value="{escape(name)}" placeholder="Lenskart" required></label>
<label>Website<input name="website" value="{escape(website)}" placeholder="lenskart.com" required></label><button>Add and start research</button></form>
<h2>Added so far ({len(rows)})</h2>
<div class="scroll"><table><tr><th>Company</th><th>Website</th><th class="num">Facts</th><th>Last research</th><th>Action</th></tr>
{items or '<tr><td colspan="5">None yet.</td></tr>'}</table></div>""")


GOALS = {"sales": "Sales", "fundraising": "Fundraising", "thought_leadership": "Thought leadership"}


def campaigns(rows, menu, problem="", typed=None):
    """typed: what the person entered, shown again when something was wrong with it."""
    typed = typed or {}

    def field(name, label, example):
        return (f'<label class="wide">{label}<input name="{name}" value="{escape(typed.get(name, ""))}" '
                f'placeholder="{example}" required></label>')

    def action(c):
        if c["writing"]:
            return f'<a href="/logs/{c["writing"]}?company={c["client_id"]}">Writing now</a>'
        if not c["facts"]:
            return f'<a href="/companies?company={c["client_id"]}">Research it first</a>'
        return f'<form method="post" action="/campaigns/{c["id"]}/draft"><button>Write a post</button></form>'

    picked = typed.get("client_id") or str(menu["company"] or "")
    clients = "".join(f'<option value="{c["id"]}"{" selected" if str(c["id"]) == picked else ""}>{escape(c["name"])}</option>'
                      for c in menu["companies"])
    goals = "".join(f'<option value="{value}"{" selected" if value == typed.get("goal") else ""}>{label}</option>'
                    for value, label in GOALS.items())
    items = "".join(f"""<tr><td>{escape(c["name"])}</td><td>{GOALS[c["goal"]]}</td><td>{escape(c["audience"])}</td><td>{escape(c["offer"])}</td>
<td>{escape(c["cta"])}</td><td class="num">{c["posts"]}</td><td class="num">{c["leads"]}</td>
<td>{f'<a href="{escape(c["form_url"])}" rel="noreferrer">Open form</a>' if c["form_url"] else "Not yet"}</td><td>{action(c)}</td></tr>""" for c in rows)
    add = f"""<form class="add" method="post" action="/campaigns/new"><label>Company<select name="client_id" required>{clients}</select></label>
<label>Goal<select name="goal">{goals}</select></label>{field("audience", "Audience", "HR heads at Indian companies")}
{field("offer", "Offer", "an eye check-up day at their office")}{field("cta", "Call to action", "Fill in the form to plan one")}
<button>Add campaign</button></form>""" if clients else '<p>Add a company first, on the <a href="/companies">Companies page</a>.</p>'
    return _layout("/campaigns", menu, f"""<h1>Campaigns</h1>
<p>A campaign says what a post is for. Add one, then click Write a post. The draft appears on the Drafts page in about a minute.</p>
{f'<p class="bad" role="alert">{escape(problem)}</p>' if problem else ""}{add}
<h2>Added so far ({len(rows)})</h2><p class="quiet">The form is made when the first post is approved.</p>
<div class="scroll"><table><tr><th>Company</th><th>Goal</th><th>Audience</th><th>Offer</th><th>Call to action</th><th class="num">Posts</th><th class="num">Leads</th><th>Form</th><th>Action</th></tr>
{items or '<tr><td colspan="9">None yet.</td></tr>'}</table></div>""", refresh=not problem and any(c["writing"] for c in rows))


def facts(rows, menu):
    items = "".join(f"""<div class="card"><strong>{escape(f["claim"])}</strong><blockquote>“{escape(f["quote"])}”</blockquote>
<span class="quiet">{escape(f["name"])}, <a href="{escape(f["source_url"])}" rel="noreferrer">source page</a></span></div>""" for f in rows)
    return _layout("/facts", menu, f"""<h1>Facts ({len(rows)})</h1>
<p>The Writer may only use these. Checked means the source page says it, not that it has been proven true.</p>
{items or '<p class="quiet">None yet.</p>'}""")


def logs(runs, menu):
    return _layout("/logs", menu, f"<h1>Logs</h1><p>Open a run to see each step the agent took, newest first.</p>{_runs(runs, menu)}")


def guide(menu):
    terms = "".join(f"<dt>{term}</dt><dd>{meaning}</dd>" for term, meaning in TERMS.items())
    states = "".join(f'<dt>{name.replace("_", " ").capitalize()}</dt><dd>{meaning}</dd>' for name, meaning in STATUS.items())
    return _layout("/guide", menu, f"<h1>Guide</h1><h2>What the words mean</h2><dl>{terms}</dl><h2>What each run status means</h2><dl>{states}</dl>")


def _long(label, text):
    """Short text is shown. Long text is folded away under its label."""
    text = str(text)
    if len(text) <= 300:
        return f"<pre>{escape(text)}</pre>"
    return f'<details><summary class="quiet">{label} ({len(text):,} characters)</summary><pre>{escape(text)}</pre></details>'


def _call(block, results):
    """One tool call: what the agent asked for, and what our code answered."""
    try:
        given = json.loads(block["arguments"])
    except ValueError:
        given = {"unreadable input": block["arguments"]}
    if isinstance(given.get("sentences"), list):
        given = {"draft": "\n".join(f'{s["text"]} {" ".join(s["facts"])}'.strip() for s in given["sentences"])}
    asked = "".join(f'<div><span class="quiet">{escape(k.replace("_", " "))}:</span> {_long("Show", v)}</div>' for k, v in given.items())
    result = results.get(block["call_id"])
    if not result:
        answer = '<p class="quiet">No answer was saved.</p>'
    elif result["is_error"]:
        answer = f'<p class="bad"><strong>Refused.</strong> The agent sees this and can try again:</p>{_long("Show the reason", result["content"])}'
    else:
        answer = f'<p class="good"><strong>Done.</strong></p>{_long("Show the result", result["content"])}'
    return f'<div class="card"><strong>{escape(TOOLS.get(block["name"], block["name"]))}</strong>{asked}{answer}</div>'


def log(run, menu):
    """One run as a list of turns. The model's private reasoning is stored encrypted, so it is left out."""
    history = run["messages"]
    results = {r["tool_use_id"]: r for m in history if m["role"] == "user" and isinstance(m["content"], list) for r in m["content"]}
    turns = ""
    for n, message in enumerate((m for m in history if m["role"] == "assistant"), 1):
        turns += f"<h2>Turn {n}</h2>"
        for block in message["content"]:
            if block["type"] == "function_call":
                turns += _call(block, results)
            elif block["type"] == "message":
                said = " ".join(c.get("text", "") for c in block["content"])
                turns += f'<div class="card"><strong>Said</strong><pre>{escape(said)}</pre></div>'
    task = f'<h2>What it was told</h2><div class="card">{_long("Show the task", history[0]["content"])}</div>' if history else ""
    return _layout("/logs", menu, f"""<p><a href="{_to("/logs", menu)}">All logs</a></p><h1>{escape(run["agent"].capitalize())} for {escape(run["name"])}</h1>
<p>{_status(run)} {STATUS[run["status"]]}</p>{_error(run)}
<p class="quiet">Started {run["started"]}. {run["input_tokens"]:,} tokens in, {run["output_tokens"]:,} out. <a href="/runs/{run["id"]}">Raw data</a></p>
{task}{turns or '<p class="quiet">No steps were saved.</p>'}""", refresh=run["status"] in ("queued", "running"))
