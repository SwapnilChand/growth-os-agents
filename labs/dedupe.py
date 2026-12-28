"""One form arrives 20 times at the same moment. How many leads do we save?"""
import threading

import labs  # noqa: F401
from app.db import conn

COPIES, ROUNDS = 20, 10


def race(save):
    """Every copy waits at the barrier, then all save at once."""
    barrier = threading.Barrier(COPIES)

    def one():
        with conn() as c:
            barrier.wait()
            save(c)
    threads = [threading.Thread(target=one) for _ in range(COPIES)]
    [t.start() for t in threads]
    [t.join() for t in threads]


def look_first(c):
    if not c.execute("SELECT 1 FROM lab_leads WHERE sid = 'priya'").fetchone():
        c.execute("INSERT INTO lab_leads VALUES ('priya')")


def let_database_decide(c):
    c.execute("INSERT INTO lab_leads VALUES ('priya') ON CONFLICT DO NOTHING")


for name, rule, save in [("look first, then insert", "", look_first), ("UNIQUE + ON CONFLICT", "UNIQUE", let_database_decide)]:
    saved = []
    for _ in range(ROUNDS):
        with conn() as c:
            c.execute(f"DROP TABLE IF EXISTS lab_leads; CREATE TABLE lab_leads (sid text {rule})")
        race(save)
        with conn() as c:
            saved.append(c.execute("SELECT count(*) FROM lab_leads").fetchone()[0])
    print(f"{name:26} leads saved in each of {ROUNDS} rounds: {saved}")
with conn() as c:
    c.execute("DROP TABLE lab_leads")
