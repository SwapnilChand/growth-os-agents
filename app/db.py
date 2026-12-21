import os
import psycopg
from dotenv import load_dotenv

load_dotenv()


def conn():
    return psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)


def apply_schema():
    path = os.path.join(os.path.dirname(__file__), "schema.sql")
    with conn() as c:
        c.execute(open(path).read())
