from fastapi import FastAPI

from app.db import apply_schema, conn  # noqa: F401

app = FastAPI(title="Growth OS")


@app.on_event("startup")
def startup():
    apply_schema()


@app.get("/health")
def health():
    return {"ok": True}


# YOU type this part:
# POST /campaigns            create a campaign
# POST /campaigns/{id}/posts create a post, return its id (goes in the Tally hidden field)
# POST /webhooks/form        Tally form submit -> insert lead (post id from hidden field)
#                            -> enqueue a 'qualify_lead' job -> return 200 fast
# GET  /campaigns/{id}/funnel posts, leads, qualified leads
