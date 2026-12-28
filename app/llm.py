"""The only file that talks to the AI provider. It translates between our loop and OpenAI."""
import functools
import json
import os
from contextvars import ContextVar
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import openai
from dotenv import load_dotenv

load_dotenv()
MODEL = os.environ.get("OPENAI_MODEL") or "gpt-6-luna"


@functools.cache
def _client():
    """One shared client. The SDK retries a failed call twice by itself; we add a time limit per call."""
    key = os.environ.get("LANGFUSE_GATEWAY_KEY")
    if not key:
        return openai.OpenAI(timeout=120)
    host = os.environ["LANGFUSE_GATEWAY_HOST"].rstrip("/")  # Langfuse passes each call on to OpenAI and records its cost
    return openai.OpenAI(base_url=f"{host}/openai/v1", api_key=key, timeout=120)


current_run = ContextVar("current_run", default="")


def _headers():
    """Groups all the calls of one agent run together in Langfuse."""
    return {"langfuse-session-id": current_run.get()} if current_run.get() else {}


@dataclass
class Block:
    """One piece of a reply. type is 'tool_use' when the model wants us to run a function."""
    type: str
    raw: Any
    id: str = ""
    name: str = ""
    input: dict = field(default_factory=dict)

    def model_dump(self, mode="json"):
        return self.raw.model_dump(mode=mode, exclude_none=True)


def to_openai(messages):
    items = []
    for m in messages:
        if isinstance(m["content"], str):
            items.append(m)
        elif m["role"] == "assistant":
            items += [block.raw for block in m["content"]]
        else:
            items += [{"type": "function_call_output", "call_id": r["tool_use_id"],
                       "output": f"ERROR: {r['content']}" if r.get("is_error") else r["content"]}
                      for r in m["content"]]
    return items


def ask_model(system, messages, specs):
    """Send the whole conversation. The reply has .stop_reason, .content (Blocks) and .usage."""
    r = _client().responses.create(
        model=MODEL, instructions=system, input=to_openai(messages), tools=specs,
        max_output_tokens=16000, extra_headers=_headers())
    if r.status != "completed":  # cut short: a function call in it may be incomplete, so parse nothing
        return SimpleNamespace(stop_reason=r.status, content=[Block(i.type, i) for i in r.output], usage=r.usage)
    content = [Block("tool_use", i, i.call_id, i.name, json.loads(i.arguments)) if i.type == "function_call"
               else Block(i.type, i) for i in r.output]
    stop = "tool_use" if any(b.type == "tool_use" for b in content) else "end_turn"
    return SimpleNamespace(stop_reason=stop, content=content, usage=r.usage)


def ask_json(system, text, schema):
    """One question, answered as JSON that fits the schema."""
    r = _client().responses.create(
        model=MODEL, instructions=system, input=text, max_output_tokens=4000, extra_headers=_headers(),
        text={"format": {"type": "json_schema", "name": "answer", "strict": True, "schema": schema}})
    if r.status != "completed":
        raise RuntimeError(f"the model did not finish: {r.status}")
    return json.loads(r.output_text)
