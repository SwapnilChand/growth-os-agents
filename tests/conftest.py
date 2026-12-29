import os

import psycopg
from dotenv import load_dotenv
from psycopg.conninfo import make_conninfo

load_dotenv()
_main = os.environ["DATABASE_URL"]
with psycopg.connect(_main, autocommit=True) as c:
    c.execute("DROP DATABASE IF EXISTS growth_test WITH (FORCE)")
    c.execute("CREATE DATABASE growth_test")
os.environ["DATABASE_URL"] = make_conninfo(_main, dbname="growth_test")
os.environ["TALLY_SIGNING_SECRET"] = "form-secret"
os.environ["REVIEWERS"] = "asha:correct-horse, ravi:battery-staple"
os.environ["TALLY_API_KEY"] = ""
os.environ["PUBLIC_URL"] = ""
os.environ["EXA_API_KEY"] = ""
os.environ["SLASHY_API_KEY"] = ""
os.environ["LANGFUSE_GATEWAY_KEY"] = ""
