"""How good is the Writer, with and without the Editor? Run: python -m labs.writing notes | no_editor

The Editor only leaves notes for the reviewer. As a gate with one redraft it cost 4 times the tokens for little gain.
"""
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import labs
from app import agents
from app.db import conn
from evals import checker as real

RUNS, meter = 6, labs.Meter()
BRIEF = ("Lenskart", "sales", "HR heads at Indian companies", "free eye check-up camp for staff", "Fill in the form to book a camp")
FACTS = [("Lenskart sells online and through more than 2,000 stores.", real.STORES),
         ("Lenskart's Bhiwadi plant can make 50 million units a year.", real.PLANT),
         ("Lenskart acquired 80% of Meller for over €40 million in 2025.", real.MELLER),
         ("Lenskart announced a majority stake in Owndays in 2022.", real.OWN)]


def setup():
    with conn() as c:
        client = c.execute("INSERT INTO clients (name, website) VALUES ('Lenskart', %s) RETURNING id",
                           (f"{uuid.uuid4().hex}.com",)).fetchone()[0]
        for claim, quote in FACTS:
            c.execute("INSERT INTO facts (client_id, claim, quote, source_url) VALUES (%s, %s, %s, 'https://en.wikipedia.org/')",
                      (client, claim, quote))
        camp = c.execute("INSERT INTO campaigns (client_id, goal, audience, offer, cta) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                         (client, *BRIEF[1:])).fetchone()[0]
    return client, camp


def one(_):
    client, camp = setup()
    run, start = agents.start_run(client, "writer"), time.time()
    agents.write(run, client, camp, *BRIEF)
    with conn() as c:
        post = c.execute("SELECT body, sentences, editor_notes FROM posts WHERE client_id = %s", (client,)).fetchone()
        status, history = c.execute("SELECT status, messages FROM agent_runs WHERE id = %s", (run,)).fetchone()
    drafts = sum(b.get("name") == "submit_draft" for m in history if m["role"] == "assistant" for b in m["content"])
    refusals = [b["content"] for m in history if m["role"] == "user" and isinstance(m["content"], list)
                for b in m["content"] if b.get("is_error")]
    return drafts if post else None, time.time() - start, post, status, refusals


if __name__ == "__main__":
    way = sys.argv[1]
    if way == "no_editor":
        agents.review = lambda body, brief: []
    with ThreadPoolExecutor(6) as pool:
        out = list(pool.map(one, range(RUNS)))
    drafts, posts = [o[0] for o in out], [o[2] for o in out if o[2]]
    used = [len({f["quote"] for s in p[1] for f in s["facts"]}) for p in posts]
    print(f"{way}: passed {len(posts)}/{RUNS}, on the first draft {drafts.count(1)}/{RUNS}, drafts needed {drafts}, "
          f"facts used per post {used}, {sum(o[1] for o in out) / RUNS:.0f}s each, {meter.take()}, {[o[3] for o in out]}")
    for o in out[:2]:
        print("--- refusals:", *[r[:400].replace("\n", " ") for r in o[4]], sep="\n    ")
    print(f"Editor rules failed per saved post: {[len(p[2]) for p in posts]}", *[n for p in posts[:3] for n in p[2]], sep="\n    ")
    for body, *_ in posts[:2]:
        print(f"--- {way} example\n{body}")
