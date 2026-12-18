"""Language models for Dirhami's agents and its chat.

Dirhami works fully without one: every figure is computed by deterministic tools.
When models are configured, the agents use them to plan, to give the Verifier a second
opinion and to write the briefing, and the chat uses them to read questions and call tools.
A model never produces a figure on its own: every number it writes is checked against the
computed results first (agent.verify_numbers), and anything that fails is withheld.

Providers, tried in this order; if one fails or is out of quota, the next one answers:
  ANTHROPIC_API_KEY (+ DIRHAMI_MODEL)                  Anthropic Messages API
  GEMINI_API_KEY (+ DIRHAMI_GEMINI_MODEL)              Google Gemini, OpenAI-compatible endpoint
  GROQ_API_KEY (+ DIRHAMI_GROQ_MODEL)                  Groq, OpenAI-compatible endpoint
  DIRHAMI_LLM_BASE_URL + DIRHAMI_LLM_KEY (+ DIRHAMI_MODEL)  any OpenAI-compatible endpoint
With no model named, Dirhami asks the provider which models it offers and picks a suitable one.
"""
from __future__ import annotations

import json
import time
import os
import re
import urllib.error
import urllib.request

TIMEOUT = 40
LAST_USED = {"name": None, "model": None}  # which provider answered the most recent call

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
GROQ_BASE = "https://api.groq.com/openai/v1"
# When no model is named: the first available id matching these, in order.
PREFER = {
    "Gemini": [r"gemini-\d+(?:\.\d+)?-flash$", r"gemini-flash-latest$", r"gemini-\d+(?:\.\d+)?-pro$", r"gemini.*flash(?!.*(?:lite|image|tts|audio|live|embed))"],
    "Groq": [r"openai/gpt-oss-120b$", r"llama-3\.3-70b-versatile$", r"gpt-oss-120b", r"70b"],
}
DEFAULT_MODEL = {"Gemini": "gemini-2.5-flash", "Groq": "llama-3.3-70b-versatile"}
# When the chosen model is busy (503), rate-limited (429) or gone (404), these are tried next, in order.
BACKUP_MODELS = {"Gemini": ["gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-flash-latest"], "Groq": ["llama-3.1-8b-instant"]}
# Groq sits behind Cloudflare, which refuses the default "Python-urllib" label with "error code: 1010".
USER_AGENT = "Dirhami/0.1 (+https://github.com/Drammeh12/Dirhami)"
_models_cache: dict[str, str] = {}


def _pick_model(name: str, base: str, key: str) -> str:
    """Ask an OpenAI-compatible provider for its models once, and choose a good general one."""
    if name in _models_cache:
        return _models_cache[name]
    chosen = DEFAULT_MODEL.get(name, "assistant")
    try:
        req = urllib.request.Request(base.rstrip("/") + "/models", headers={"authorization": f"Bearer {key}", "user-agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 (fixed provider URL)
            ids = [m.get("id", "").removeprefix("models/") for m in json.loads(r.read()).get("data", [])]
        def version(i):
            return tuple(int(x) for x in re.findall(r"\d+", i)[:2]) or (0,)
        for pat in PREFER.get(name, []):
            hits = sorted((i for i in ids if re.search(pat, i)), key=version, reverse=True)
            if hits:
                chosen = hits[0]
                break
    except Exception:  # noqa: BLE001 - the default name is used instead
        pass
    _models_cache[name] = chosen
    return chosen


def providers() -> list[dict]:
    out = []
    if os.environ.get("ANTHROPIC_API_KEY"):
        out.append({"kind": "anthropic", "name": "Claude", "url": os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com") + "/v1/messages",
                    "key": os.environ["ANTHROPIC_API_KEY"], "model": os.environ.get("DIRHAMI_MODEL", "claude-sonnet-5-5")})
    for name, env, base, menv in (("Gemini", "GEMINI_API_KEY", GEMINI_BASE, "DIRHAMI_GEMINI_MODEL"), ("Groq", "GROQ_API_KEY", GROQ_BASE, "DIRHAMI_GROQ_MODEL")):
        base = os.environ.get(f"DIRHAMI_{name.upper()}_BASE_URL", base).rstrip("/")  # for tests or a private gateway
        if os.environ.get(env):
            out.append({"kind": "openai", "name": name, "base": base, "url": base + "/chat/completions", "key": os.environ[env],
                        "model": os.environ.get(menv) or None})
    if os.environ.get("DIRHAMI_LLM_BASE_URL") and os.environ.get("DIRHAMI_LLM_KEY"):
        base = os.environ["DIRHAMI_LLM_BASE_URL"].rstrip("/")
        out.append({"kind": "openai", "name": "Model", "base": base, "url": base + "/chat/completions",
                    "key": os.environ["DIRHAMI_LLM_KEY"], "model": os.environ.get("DIRHAMI_MODEL", "assistant")})
    return out


def _model(cfg: dict) -> str:
    if not cfg.get("model"):
        cfg["model"] = _pick_model(cfg["name"], cfg["base"], cfg["key"])
    return cfg["model"]


def config() -> dict | None:
    p = providers()
    return p[0] if p else None


def available() -> bool:
    return bool(providers())


def describe() -> dict:
    """For the app: which providers are set up, in the order they are tried (no keys)."""
    return {"on": available(), "providers": [p["name"] for p in providers()]}


def _post(url, headers, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json", "user-agent": USER_AGENT, "accept": "application/json", **headers}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 (URL comes from the operator's settings)
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        # The provider's own reason (quota, model name, bad request) goes to the server log; never the key.
        detail = e.read()[:300].decode("utf-8", "replace").replace("\n", " ")
        raise RuntimeError(f"HTTP {e.code}: {detail}") from None
    except TimeoutError:
        raise RuntimeError("HTTP 504: no reply in time") from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, TimeoutError) or "timed out" in str(e.reason):
            raise RuntimeError("HTTP 504: no reply in time") from None
        raise


_resting: dict[str, float] = {}  # provider -> time until which it is skipped after every model was busy
REST_SECONDS = 300
RETRY_CODES = ("HTTP 503", "HTTP 429", "HTTP 500", "HTTP 502", "HTTP 504")


def _openai(cfg: dict, body: dict) -> dict:
    """Call an OpenAI-compatible provider. A busy model is asked once more after a short wait,
    then the provider's backup models are tried. The model that answered is kept for next time."""
    if _resting.get(cfg["name"], 0) > time.time():
        raise RuntimeError("HTTP 503: was busy a moment ago, so it is skipped for a few minutes")
    first = _model(cfg)
    models = [first] + [m for m in BACKUP_MODELS.get(cfg["name"], []) if m != first]
    last = None
    for i, model in enumerate(models):
        for attempt in range(2 if i == 0 else 1):
            try:
                resp = _post(cfg["url"], {"authorization": f"Bearer {cfg['key']}"}, {**body, "model": model})
                if model != first:
                    print(f"[ai] {cfg['name']}: {first} was busy, {model} answered instead", flush=True)
                    cfg["model"] = model
                    _models_cache[cfg["name"]] = model
                return resp
            except RuntimeError as ex:
                last = ex
                msg = str(ex)
                if msg.startswith("HTTP 504: no reply"):
                    # Waiting again (or on a backup) would hold every step up: rest this provider now.
                    _resting[cfg["name"]] = time.time() + REST_SECONDS
                    raise
                if attempt == 0 and i == 0 and msg.startswith(RETRY_CODES):
                    time.sleep(2)
                    continue
                if not (msg.startswith(RETRY_CODES) or msg.startswith("HTTP 404")):
                    raise  # a wrong key or a bad request: another model will not help
                break
    _resting[cfg["name"]] = time.time() + REST_SECONDS  # every model busy: let the next provider answer for a while
    raise last


def _log(name: str, ex: Exception):
    print(f"[ai] {name} did not answer: {str(ex)[:300]}", flush=True)


def _fn(t: dict) -> dict:
    """An OpenAI-style function. A tool without arguments sends no parameters: Gemini refuses an empty object."""
    f = {"name": t["name"], "description": t["description"]}
    if (t.get("schema") or {}).get("properties"):
        f["parameters"] = t["schema"]
    return {"type": "function", "function": f}


def complete(system: str, user: str, max_tokens: int = 3000) -> tuple[str, dict] | None:
    """One plain answer, no tools. Tries each provider in turn; None when every one fails."""
    for cfg in providers():
        try:
            if cfg["kind"] == "anthropic":
                resp = _post(cfg["url"], {"x-api-key": cfg["key"], "anthropic-version": "2023-06-01"},
                             {"model": cfg["model"], "max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": user}]})
                text = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
            else:
                resp = _openai(cfg, {"max_tokens": max_tokens, "temperature": 0.2,
                              "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
                text = resp["choices"][0]["message"].get("content") or ""
            used = {"name": cfg["name"], "model": cfg["model"]}
            LAST_USED.update(used)
            print(f"[ai] {cfg['name']} ({cfg['model']}) answered", flush=True)
            return text.strip(), used
        except Exception as ex:  # noqa: BLE001 - quota, network or format trouble: the next provider answers
            _log(cfg["name"], ex)
            continue
    return None


def test_each() -> list[dict]:
    """Settings, "Test the AI connection": one tiny question to every provider, each on its own.
    Returns name, model, whether it answered and, if not, the provider's own reason (never the key)."""
    out = []
    for cfg in providers():
        try:
            if cfg["kind"] == "anthropic":
                _post(cfg["url"], {"x-api-key": cfg["key"], "anthropic-version": "2023-06-01"},
                      {"model": cfg["model"], "max_tokens": 20, "messages": [{"role": "user", "content": "Reply with OK."}]})
            else:
                r = _openai(cfg, {"max_tokens": 200, "messages": [{"role": "user", "content": "Reply with OK."}]})
                r["choices"][0]["message"]
            out.append({"name": cfg["name"], "model": cfg.get("model"), "ok": True, "error": None})
        except Exception as ex:  # noqa: BLE001
            msg = str(ex)
            for p in providers():
                msg = msg.replace(p["key"], "•••")
            out.append({"name": cfg["name"], "model": cfg.get("model"), "ok": False, "error": msg[:300]})
    return out


def complete_json(system: str, user: str, max_tokens: int = 3000) -> tuple[dict, dict] | None:
    """Like complete(), but the answer must be one JSON object; anything else counts as no answer."""
    r = complete(system + "\nReply with one JSON object only, no other text.", user, max_tokens)
    if not r:
        return None
    text, used = r
    m = re.search(r"\{.*\}", text, re.S)
    try:
        obj = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        obj = None
    if not isinstance(obj, dict):
        print(f"[ai] {used['name']} ({used.get('model')}) did not reply with JSON ({len(text)} characters); answer not used", flush=True)
        return None
    return obj, used


def chat(system: str, messages: list[dict], tools: list[dict], call_tool, max_rounds: int = 5) -> tuple[str, list[dict]]:
    """Run a tool-using conversation, on the first provider that answers.
    call_tool(name, args) -> result_dict. Returns (final_text, tool_results_seen)."""
    errors = []
    for cfg in providers():
        try:
            out = _chat_one(cfg, system, messages, tools, call_tool, max_rounds)
            LAST_USED.update({"name": cfg["name"], "model": cfg.get("model")})
            return out
        except Exception as ex:  # noqa: BLE001 - try the next provider
            _log(cfg["name"], ex)
            errors.append(f"{cfg['name']}: {str(ex)[:120]}")
    raise RuntimeError("no model answered: " + "; ".join(errors) if errors else "no model configured")


def _chat_one(cfg: dict, system: str, messages: list[dict], tools: list[dict], call_tool, max_rounds: int) -> tuple[str, list[dict]]:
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
        resp = _openai(cfg, {"messages": msgs, "max_tokens": 4000,
                      "tools": [_fn(t) for t in tools]})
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
