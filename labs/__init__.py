"""Small experiments that compare ways to build each part. They use the test database only."""
import os

from dotenv import load_dotenv
from openai.resources.responses import Responses
from psycopg.conninfo import make_conninfo

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
os.environ["DATABASE_URL"] = make_conninfo(os.environ["DATABASE_URL"], dbname="growth_test")

from app.db import apply_schema  # noqa: E402

apply_schema()


class Meter:
    """Counts model calls and tokens made by this process."""
    def __init__(self):
        self.usage = []
        real = Responses.create

        def create(*args, **kw):
            r = real(*args, **kw)
            self.usage.append((r.usage.input_tokens, r.usage.output_tokens))
            return r
        Responses.create = create

    def take(self):
        used, self.usage = self.usage, []
        return f"{len(used)} calls, {sum(u[0] for u in used):,} tokens in, {sum(u[1] for u in used):,} out"
