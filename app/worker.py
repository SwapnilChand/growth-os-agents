"""The worker runs queued agent runs, one at a time. Start it with: uv run python -m app.worker

The web server only adds jobs, so restarting it loses nothing. If a worker dies in the middle of a job,
the job's lease runs out and a worker takes it again. After 3 tries the run is marked as failed.
"""
import time
import traceback

from psycopg.types.json import Jsonb

from app import agents
from app.db import apply_schema, conn

MAX_ATTEMPTS = 3

# The lease is fixed at 15 minutes and a run takes about 1. A run that outlives its lease
# could start twice: renew the lease after each model reply if runs get that long.
CLAIM = """UPDATE jobs SET attempts = attempts + 1, lease_until = now() + interval '15 minutes'
WHERE id = (SELECT id FROM jobs WHERE lease_until IS NULL OR lease_until < now()
            ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED)
RETURNING id, run_id, args, attempts, (SELECT agent FROM agent_runs WHERE agent_runs.id = run_id),
          (SELECT status FROM agent_runs WHERE agent_runs.id = run_id)"""


def enqueue(client_id, agent, *args):
    """Record a run and its job together, so neither can exist without the other.
    If this company is already being researched, return that run instead."""
    with conn() as c, c.transaction():
        new = c.execute("INSERT INTO agent_runs (client_id, agent) VALUES (%s, %s) ON CONFLICT DO NOTHING RETURNING id",
                        (client_id, agent)).fetchone()
        if not new:
            # The run may finish just before this line, so fall back to the newest one.
            return c.execute("SELECT id FROM agent_runs WHERE client_id = %s AND agent = %s "
                             "ORDER BY status = 'running' DESC, created_at DESC LIMIT 1", (client_id, agent)).fetchone()[0]
        run_id = new[0]
        c.execute("INSERT INTO jobs (run_id, args) VALUES (%s, %s)", (run_id, Jsonb([str(a) for a in args])))
    return run_id


def claim():
    """Take the oldest free job, or return None. Two workers can never get the same one."""
    with conn() as c:
        return c.execute(CLAIM).fetchone()


def work_once():
    """Take one job and run it. Returns False when there was nothing to do."""
    job = claim()
    if not job:
        return False
    job_id, run_id, args, attempts, agent, status = job
    if status != "running":
        pass  # the run finished, but its worker died before it could delete the job
    elif attempts > MAX_ATTEMPTS:
        with conn() as c:
            c.execute("UPDATE agent_runs SET status = 'failed', error = %s WHERE id = %s",
                      (f"gave up after {MAX_ATTEMPTS} tries", run_id))
    else:
        {"researcher": agents.research, "writer": agents.write}[agent](run_id, *args)
    with conn() as c:
        c.execute("DELETE FROM jobs WHERE id = %s", (job_id,))
    return True


if __name__ == "__main__":
    apply_schema()
    while True:
        try:
            idle = not work_once()
        except Exception:  # for example the database restarting: report it and keep going
            traceback.print_exc()
            idle = True
        if idle:
            time.sleep(2)  # Polling. LISTEN/NOTIFY would wake the worker at once.
