"""Optional language model for open questions.

Dirhami works fully without one: every figure is computed by deterministic tools.
When a model is configured it is used to read questions and write answers, calling the
same tools; it never receives the right to produce a figure on its own (see agent.py,
where every number in its answer is checked against the tool results).

Two wire formats are supported, chosen by environment variables:
  ANTHROPIC_API_KEY (+ DIRHAMI_MODEL)            Anthropic Messages API with tool use
  DIRHAMI_LLM_BASE_URL + DIRHAMI_LLM_KEY (+ model) any OpenAI-compatible /chat/completions
                                                  endpoint, for example an ObeyMe gateway
"""
from __future__ import annotations

import json
import os
import urllib.request

TIMEOUT = 40


def config() -> dict | None:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return {"kind": "anthropic", "url": os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com") + "/v1/messages",
                "key": os.environ["ANTHROPIC_API_KEY"], "model": os.environ.get("DIRHAMI_MODEL", "claude-sonnet-5-5")}
    if os.environ.get("DIRHAMI_LLM_BASE_URL") and os.environ.get("DIRHAMI_LLM_KEY"):
        return {"kind": "openai", "url": os.environ["DIRHAMI_LLM_BASE_URL"].rstrip("/") + "/chat/completions",
                "key": os.environ["DIRHAMI_LLM_KEY"], "model": os.environ.get("DIRHAMI_MODEL", "assistant")}
    return None


def available() -> bool:
    return config() is not None


def _post(url, headers, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"content-type": "application/json", **headers}, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 (URL comes from the operator's settings)
        return json.loads(r.read())


def chat(system: str, messages: list[dict], tools: list[dict], call_tool, max_rounds: int = 5) -> tuple[str, list[dict]]:
    """Run a tool-using conversation. call_tool(name, args) -> (result_dict, trace_step).
    Returns (final_text, tool_results_seen)."""
    cfg = config()
    if not cfg:
        raise RuntimeError("no model configured")
    seen = []
    if cfg["kind"] == "anthropic":
        msgs = [{"role": m["role"], "content": m["content"]} for m in messages]
        for _ in range(max_rounds):
            resp = _post(cfg["url"], {"x-api-key": cfg["key"], "anthropic-version": "2023-06-01"},
                         {"model": cfg["model"], "max_tokens": 1200, "system": system, "messages": msgs,
                          "tools": [{"name": t["name"], "description": t["description"], "input_schema": t["schema"]} for t in tools]})
            blocks = resp.get("content", [])
            uses = [b for b in blocks if b.get("type") == "tool_use"]
            if not uses:
                return "".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip(), seen
            msgs.append({"role": "assistant", "content": blocks})
            results = []
            for u in uses:
                out = call_tool(u["name"], u.get("input") or {})
                seen.append(out)
                results.append({"type": "tool_result", "tool_use_id": u["id"], "content": json.dumps(out, ensure_ascii=False)[:20000]})
            msgs.append({"role": "user", "content": results})
        raise RuntimeError("too many tool rounds")
    msgs = [{"role": "system", "content": system}] + [{"role": m["role"], "content": m["content"]} for m in messages]
    for _ in range(max_rounds):
        resp = _post(cfg["url"], {"authorization": f"Bearer {cfg['key']}"},
                     {"model": cfg["model"], "messages": msgs, "max_tokens": 1200,
                      "tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"], "parameters": t["schema"]}} for t in tools]})
        msg = resp["choices"][0]["message"]
        calls = msg.get("tool_calls") or []
        if not calls:
            return (msg.get("content") or "").strip(), seen
        msgs.append({"role": "assistant", "content": msg.get("content"), "tool_calls": calls})
        for c in calls:
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            out = call_tool(c["function"]["name"], args)
            seen.append(out)
            msgs.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps(out, ensure_ascii=False)[:20000]})
    raise RuntimeError("too many tool rounds")
