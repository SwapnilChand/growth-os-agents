# growth os

give it a company, it researches it, drafts a linkedin post using only facts it can prove, and tracks which post a lead came from. a person approves every draft. nothing gets posted to linkedin by itself.

testing it with Lenskart for now. this branch is the full version, `main` has the basic one.

## how it works
- **researcher**: agent that searches the web with [exa](https://exa.ai), reads pages and saves facts. every fact needs an exact quote from the page. with no exa key it uses wikipedia
- **writer**: agent that turns those facts + a campaign into a post
- **fact checker**: separate llm call that checks every sentence of the post against its quotes. if one fails, the draft goes back to the writer
- **prose** (optional): a [writing model](https://labs.slashy.com/prose) that rewords the draft. the fact checker runs again on the new wording, and a sentence that fails goes back to how it was
- **editor**: leaves notes on the writing for whoever reviews it. never blocks a post
- **langfuse** (optional): every openai call goes through its gateway, so we can see what each run costs
- **you**: approve or reject on the dashboard. agents have no tool to approve anything
- **forms** (optional): when the first post of a campaign is approved, it makes a [tally](https://tally.so) form for that campaign. every approved post gets the form link with its own `post_id` in it. thought leadership posts don't get one
- **leads**: the form's answers hit a webhook, so each lead links back to its post

both agents use the same loop in `app/loop.py`: ask the model, run the tools it asks for, send back the results, repeat. max 8 turns. if a reply gets cut off it is not saved, we just ask again.

## grounding
exa only finds the pages. our code checks that every quote is really on the page, then the fact checker checks each sentence against those quotes. this proves the page says it, not that it is true.

## run it
needs python 3.11+, [uv](https://docs.astral.sh/uv/) and postgres installed locally.

```bash
cp .env.example .env
./db.sh start
uv run uvicorn app.main:app --reload
uv run python -m app.worker   # in a second terminal
```

in `.env` set `DATABASE_URL=postgresql://growth@localhost:5433/growth`, your `OPENAI_API_KEY`, and `REVIEWERS=name:password` to log in. the exa, slashy, langfuse and tally keys are optional. for tally answers to reach the app, it needs a public address in `PUBLIC_URL` and any long random text in `TALLY_SIGNING_SECRET`.

## try it with lenskart
everything is on the dashboard, http://localhost:8000. the api is on http://localhost:8000/docs if you want it.

1. **Companies**: add `Lenskart` with `lenskart.com`. if it's already there, click Research again. takes a minute or two
2. **Facts**: see what it found, each fact with its quote and source
3. **Campaigns**: pick Lenskart, goal Sales, and fill in
   - audience: `HR heads at Indian companies with over 200 employees`
   - offer: `an eye check-up day for employees at their office`
   - call to action: `Fill in the form to plan one for your team`
4. click **Write a post**. takes under a minute
5. **Drafts**: click the post to read it next to its sources, then approve or reject
6. with a tally key, the approved post now ends with its form link
7. **Logs**: see every step the agents took

this is a demo. lenskart is not a client, so don't publish the post or share its form.

tests: `uv run pytest` (needs the db running, no openai calls)

fact checker eval: `uv run python -m evals.checker` (calls openai)

## dashboard
- **home**: latest run, counts and what to do next
- **companies**: add one, see its facts and research it again
- **campaigns**: add one, write a post for it, see its form and how many leads it brought
- **drafts**: each post with the quote behind every fact
- **facts**: everything the researcher saved
- **logs**: every step an agent took, including what got refused and why
- **guide**: what the words mean

the dropdown in the sidebar filters by company.

## can add next
- **auto campaigns**: an agent that reads the facts and suggests campaigns, then drafts start on their own. a person still confirms the offer, since that's a promise the company has to keep
- **editor in the dashboard**: edit the suggested posts per campaign. an edited post goes through the fact checker again
- **client uploads**: the client adds photos, videos and notes from an event, and posts get built around it. an event gives a post a reason to exist
- **ai images and videos**: made only where they help, in the brand's own colours and style. each one goes through a quality check and a person, and never a fake photo of something that looks real
- **google check grounding**: a second opinion on the facts
- **post button**: one click to post an approved draft to linkedin, using buffer or linkedin's own api (that one needs linkedin to approve the app first). for now you copy and post it by hand
- **apollo**: know more about a lead, like their role and company size

## TODO
- stop double runs for the writer
- docker, ci and deployment
