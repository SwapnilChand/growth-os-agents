"""8 workers share 80 jobs of 20 ms. Then a worker dies in the middle of a job."""
import threading
import time

import labs  # noqa: F401
from app.db import conn

JOBS, WORKERS, WORK = 80, 8, 0.02


def reset(n=JOBS):
    with conn() as c:
        c.execute("DROP TABLE IF EXISTS lab_jobs; CREATE TABLE lab_jobs (id serial, status text DEFAULT 'queued', "
                  "runs int DEFAULT 0, lease timestamptz)")
        c.execute("INSERT INTO lab_jobs (status) SELECT 'queued' FROM generate_series(1, %s)", (n,))


def left(c):
    return c.execute("SELECT count(*) FROM lab_jobs WHERE status = 'queued'").fetchone()[0]


def work(c, job):
    time.sleep(WORK)
    c.execute("UPDATE lab_jobs SET status = 'done', runs = runs + 1 WHERE id = %s", (job,))


def no_lock(c):
    row = c.execute("SELECT id FROM lab_jobs WHERE status = 'queued' ORDER BY id LIMIT 1").fetchone()
    if row:
        work(c, row[0])


def hold(lock):
    def step(c):
        with c.transaction():
            row = c.execute(f"SELECT id FROM lab_jobs WHERE status = 'queued' ORDER BY id LIMIT 1 {lock}").fetchone()
            if row:
                work(c, row[0])
    return step


CLAIM = """UPDATE lab_jobs SET status = 'running', lease = now() + interval '1 second' WHERE id = (
    SELECT id FROM lab_jobs WHERE status = 'queued' OR (status = 'running' AND lease < now())
    ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING id"""


def lease(c):
    row = c.execute(CLAIM).fetchone()
    if row:
        work(c, row[0])


def worker(step):
    with conn() as c:
        while left(c):
            step(c)


for name, step in [("no lock", no_lock), ("FOR UPDATE", hold("FOR UPDATE")),
                   ("SKIP LOCKED, hold it", hold("FOR UPDATE SKIP LOCKED")), ("SKIP LOCKED, lease", lease)]:
    reset()
    start = time.time()
    threads = [threading.Thread(target=worker, args=(step,)) for _ in range(WORKERS)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    with conn() as c:
        twice = c.execute("SELECT count(*) FROM lab_jobs WHERE runs > 1").fetchone()[0]
    print(f"{name:22} {time.time() - start:5.2f}s   jobs run more than once: {twice}/{JOBS}")

print("\nA worker dies halfway. Can another worker pick the job up?")
reset(1)
dead = conn()
dead.execute("UPDATE lab_jobs SET status = 'running'")
dead.close()
with conn() as c:
    print("mark running, no lease  ", "yes" if left(c) else "no, it says 'running' forever")
reset(1)
dead = conn()
dead.execute("BEGIN")
dead.execute("SELECT id FROM lab_jobs FOR UPDATE SKIP LOCKED")
dead.close()
time.sleep(0.2)
with conn() as c:
    got = c.execute("SELECT id FROM lab_jobs WHERE status = 'queued' FOR UPDATE SKIP LOCKED").fetchone()
    print("hold the lock           ", "yes, at once, but it holds a database connection for the whole job" if got else "no")
reset(1)
dead = conn()
dead.execute(CLAIM)
dead.close()
with conn() as c:
    early = c.execute(CLAIM).fetchone()
    time.sleep(1.1)
    late = c.execute(CLAIM).fetchone()
    print("lease                   ", f"before it ends: {'yes' if early else 'no'}, after it ends: {'yes' if late else 'no'}")
    c.execute("DROP TABLE lab_jobs")
