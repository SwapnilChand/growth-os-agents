import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import agents, worker
from app.db import apply_schema, conn


@pytest.fixture
def client():
    apply_schema()
    with conn() as c:
        c.execute("DELETE FROM jobs")
        return c.execute("INSERT INTO clients (name, website) VALUES ('Acme', %s) RETURNING id",
                         (f"{uuid.uuid4().hex}.com",)).fetchone()[0]


def run_status(run_id):
    with conn() as c:
        return c.execute("SELECT status, error FROM agent_runs WHERE id = %s", (run_id,)).fetchone()


def test_workers_never_take_the_same_job(client):
    runs = {worker.enqueue(client, "writer", client, "Acme", "a.com") for _ in range(5)}
    with ThreadPoolExecutor(10) as pool:
        taken = [job for job in pool.map(lambda _: worker.claim(), range(10)) if job]
    assert {job[1] for job in taken} == runs and len(taken) == 5


def test_a_dead_workers_job_is_taken_again_when_its_lease_ends(client):
    worker.enqueue(client, "researcher", client, "Acme", "a.com")
    first = worker.claim()
    assert worker.claim() is None
    with conn() as c:
        c.execute("UPDATE jobs SET lease_until = now() - interval '1 second'")
    again = worker.claim()
    assert again[0] == first[0] and again[3] == 2


def test_a_finished_job_is_removed(client, monkeypatch):
    calls = []
    monkeypatch.setattr(agents, "research", lambda *args: calls.append(args))
    run = worker.enqueue(client, "researcher", client, "Acme", "a.com")
    assert worker.work_once() is True
    assert calls == [(run, str(client), "Acme", "a.com")]
    assert worker.work_once() is False


def test_a_run_that_already_finished_is_not_run_again(client, monkeypatch):
    monkeypatch.setattr(agents, "research", lambda *args: pytest.fail("must not run again"))
    run = worker.enqueue(client, "researcher", client, "Acme", "a.com")
    with conn() as c:
        c.execute("UPDATE agent_runs SET status = 'done' WHERE id = %s", (run,))
    assert worker.work_once() is True
    assert run_status(run) == ("done", None) and worker.claim() is None


def test_gives_up_after_three_tries(client, monkeypatch):
    monkeypatch.setattr(agents, "research", lambda *args: pytest.fail("must not run again"))
    run = worker.enqueue(client, "researcher", client, "Acme", "a.com")
    with conn() as c:
        c.execute("UPDATE jobs SET attempts = 3")
    assert worker.work_once() is True
    assert run_status(run) == ("failed", "gave up after 3 tries")
    assert worker.claim() is None


def test_two_clicks_start_one_research_run(client):
    with ThreadPoolExecutor(8) as pool:
        runs = set(pool.map(lambda _: worker.enqueue(client, "researcher", client, "Acme", "a.com"), range(8)))
    assert len(runs) == 1
    with conn() as c:
        assert c.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1
        c.execute("UPDATE agent_runs SET status = 'done' WHERE client_id = %s", (client,))
    assert worker.enqueue(client, "researcher", client, "Acme", "a.com") not in runs
