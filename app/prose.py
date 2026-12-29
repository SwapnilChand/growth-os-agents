"""Prose, a writing model from Slashy Labs, rewords a finished draft so it reads less like a machine wrote it."""
import os
import re

import openai

PROMPT = """Reword this LinkedIn post in plain, natural words. A company is speaking on its own page, so keep we, our and us, and never use I, me, my or DM. It is given as numbered sentences.
Return the same numbered sentences, one per line, with the same count and order.
Keep every name, number, date and claim exactly as it is. Add nothing new. Return only the numbered lines.

"""


def reword(sentences):
    """Return the sentences reworded, in the same order. Raises if Prose fails or changes how many there are."""
    client = openai.OpenAI(base_url="https://api.slashy.com/v1", api_key=os.environ["SLASHY_API_KEY"], timeout=40, max_retries=1)
    listing = "\n".join(f"{n}. {' '.join(s.split())}" for n, s in enumerate(sentences, 1))
    reply = client.chat.completions.create(model="prose", messages=[{"role": "user", "content": PROMPT + listing}])
    lines = re.findall(r"^\s*(\d+)\.\s+(\S.*?)\s*$", reply.choices[0].message.content or "", re.M)
    if [int(n) for n, _ in lines] != list(range(1, len(sentences) + 1)):
        raise ValueError("Prose did not return one line per sentence")
    return [text for _, text in lines]
