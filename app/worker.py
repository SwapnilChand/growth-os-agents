# YOU type this part: the queue worker.
# loop: pick one queued job with FOR UPDATE SKIP LOCKED, run it, mark done,
# on error bump attempts and push run_after out; give up after 3.
# qualify_lead: score the lead against the campaign's ideal customer (stub the LLM for now).
