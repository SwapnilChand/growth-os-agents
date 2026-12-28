# growth os

give it a company, it researches it, drafts a linkedin post using only facts it can prove, and tracks which post a lead came from. a person approves every draft. nothing gets posted to linkedin by itself.

testing it with Lenskart for now.

## how it works
- **researcher**: agent that reads wikipedia and saves facts. every fact needs an exact quote from the page
- **writer**: agent that turns those facts + a campaign into a post
- **fact checker**: separate llm call that checks each sentence against its quotes. if one fails, the whole draft goes back to the writer
- **you**: approve or reject on the dashboard. agents have no tool to approve anything
- **leads**: a tally form with a hidden `post_id` hits a webhook, so each lead links back to its post

both agents use the same loop in `app/loop.py`: ask the model, run the tools it asks for, send back the results, repeat. max 8 turns. if a reply gets cut off it is not saved, we just ask again.

## run it
needs python 3.11+, [uv](https://docs.astral.sh/uv/) and postgres installed locally.

```bash
cp .env.example .env
./db.sh start
uv run uvicorn app.main:app --reload
```

in `.env` set `DATABASE_URL=postgresql://growth@localhost:5433/growth` and your `OPENAI_API_KEY`.

dashboard is on http://localhost:8000 and the api is on http://localhost:8000/docs. on the api page:
1. `POST /clients` with a name and website
2. `POST /clients/{client_id}/research`, takes about a minute
3. `POST /campaigns` with the goal, audience, offer and cta
4. `POST /campaigns/{campaign_id}/write`
5. open Drafts and approve or reject

tests: `uv run pytest` (needs the db running, no openai calls)

fact checker eval: `uv run python -m evals.checker` (calls openai)

## dashboard
- **home**: latest run, counts and what to do next
- **drafts**: each post with the quote behind every fact
- **facts**: everything the researcher saved
- **logs**: every step an agent took, including what got refused and why
- **guide**: what the words mean

## TODO
- job queue with a separate worker. right now runs live inside the server, so a restart kills them
- login. there is none yet, so only run it locally
- stop double runs when research is clicked twice
- check the whole post in one call instead of one call per sentence
- something that judges the writing, not just the facts
- sources other than wikipedia
- images for posts
- docker, ci and deployment

a fact being "checked" means the page says it, not that it is true.
