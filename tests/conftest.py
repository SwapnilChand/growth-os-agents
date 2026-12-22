# Tests use their own database, so they never touch the data you see on the dashboard.
import os

import psycopg
from dotenv import load_dotenv
from psycopg.conninfo import make_conninfo

load_dotenv()
_main = os.environ["DATABASE_URL"]
with psycopg.connect(_main, autocommit=True) as c:
    if not c.execute("SELECT 1 FROM pg_database WHERE datname = 'growth_test'").fetchone():
        c.execute("CREATE DATABASE growth_test")
os.environ["DATABASE_URL"] = make_conninfo(_main, dbname="growth_test")
os.environ.pop("TALLY_SIGNING_SECRET", None)
