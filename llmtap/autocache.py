"""`--auto-cache`: add prompt-cache breakpoints to Anthropic Messages requests that have none.

Many apps never set ``cache_control``, so they pay full input price for the same system prompt and tool
definitions on every call. With auto-cache on, llmtap adds up to two explicit breakpoints before forwarding:

* one on the **static prefix**: the last system block, or the last tool definition when there is no system
  prompt. This is the expensive part that repeats on every call;
* one on the **conversation tail** (the last block of the last user message), only in a multi-turn conversation,
  so each turn reads the previous turn's history from the cache.

Requests that already carry any ``cache_control`` (Claude Code, and anything else that manages its own cache) are
left exactly as they are. So are prefixes below the model's minimum cacheable length, which would never cache
anyway, and single-turn requests' tails, which would pay the cache-write premium on text that is never read back.
Only the Anthropic Messages API on ``POST .../v1/messages`` is touched; Bedrock, other providers and token counting
are not. The dev cache and cassettes key on the request as your app sent it, so turning this on or off doesn't
change what they match.
"""
from __future__ import annotations

import json
import re
from typing import Any

EPHEMERAL = {"type": "ephemeral"}
# blocks a cache_control marker can sit on (thinking blocks can't carry one)
_ELIGIBLE = {"text", "image", "document", "tool_use", "tool_result", "search_result"}
TAG = "auto_cache"


def min_cacheable_tokens(model: str | None) -> int:
    """Smallest prefix the model caches; shorter ones silently don't cache (no error, no write)."""
    m = (model or "").lower()
    if re.search(r"opus-4-[56]|haiku-4-5", m):
        return 4096
    if re.search(r"opus-4-7|haiku-3-5|3-5-haiku|3-haiku|mythos-preview", m):   # incl. claude-3-5-haiku-*
        return 2048
    if re.search(r"sonnet-5(?![-.]5)", m):          # Claude Sonnet 5 (not 5.5)
        return 1024
    if re.search(r"(opus|sonnet|haiku|fable|mythos)-5", m):
        return 512
    return 1024                                     # Opus 4.8, Sonnet 4.x and unknown models


def estimate_tokens(obj: Any) -> int:
    """Rough token count (about 4 characters per token) of a JSON value. Good enough to compare with a minimum."""
    if obj is None:
        return 0
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return len(text) // 4


def has_cache_control(obj: Any, depth: int = 0) -> bool:
    if depth > 64:
        return True             # absurdly nested: treat as "managed elsewhere" and leave it alone
    if isinstance(obj, dict):
        return "cache_control" in obj or any(has_cache_control(v, depth + 1) for v in obj.values())
    if isinstance(obj, list):
        return any(has_cache_control(v, depth + 1) for v in obj)
    return False


def is_messages_call(method: str, upstream_path: str) -> bool:
    path = upstream_path.split("?", 1)[0].rstrip("/")
    return method.upper() == "POST" and path.endswith("/v1/messages")


def _mark_last(blocks: list[Any]) -> bool:
    """Put a breakpoint on the last eligible block of a content list (walking backward past ineligible ones)."""
    for i in range(len(blocks) - 1, -1, -1):
        b = blocks[i]
        if isinstance(b, dict) and b.get("type") in _ELIGIBLE:
            if b.get("type") == "text" and not str(b.get("text") or "").strip():
                continue        # an empty text block can't carry a breakpoint
            blocks[i] = {**b, "cache_control": dict(EPHEMERAL)}
            return True
    return False


def apply(req: Any, model: str | None = None, *, maybe_managed: bool = True) -> tuple[dict | None, list[str]]:
    """(rewritten request, where breakpoints went) or (None, []) when the request should be left alone.
    ``maybe_managed=False`` says the raw body never mentions cache_control, which skips walking all of it."""
    if not isinstance(req, dict) or (maybe_managed and has_cache_control(req)):
        return None, []
    msgs = req.get("messages")
    if not isinstance(msgs, list) or not msgs:
        return None, []
    out = dict(req)
    placed: list[str] = []
    minimum = min_cacheable_tokens(model or req.get("model"))
    system, tools = out.get("system"), out.get("tools")
    prefix = estimate_tokens(tools) + estimate_tokens(system)

    if prefix >= minimum:
        if isinstance(system, str) and system.strip():
            out["system"] = [{"type": "text", "text": system, "cache_control": dict(EPHEMERAL)}]
            placed.append("system")
        elif isinstance(system, list) and system:
            blocks = list(system)
            if _mark_last(blocks):
                out["system"] = blocks
                placed.append("system")
        if not placed and isinstance(tools, list) and tools and isinstance(tools[-1], dict):
            out["tools"] = [*tools[:-1], {**tools[-1], "cache_control": dict(EPHEMERAL)}]
            placed.append("tools")

    # the conversation tail: only once there's history to reuse (user, assistant, user, ...)
    last = msgs[-1]
    if (len(msgs) >= 3 and isinstance(last, dict) and last.get("role") == "user"
            and prefix + estimate_tokens(msgs) >= minimum):
        content = last.get("content")
        new_last: dict | None = None
        if isinstance(content, str) and content.strip():
            new_last = {**last, "content": [{"type": "text", "text": content, "cache_control": dict(EPHEMERAL)}]}
        elif isinstance(content, list) and content:
            blocks = list(content)
            if _mark_last(blocks):
                new_last = {**last, "content": blocks}
        if new_last is not None:
            out["messages"] = [*msgs[:-1], new_last]
            placed.append("conversation")

    return (out, placed) if placed else (None, [])


def rewrite_body(body: bytes, model: str | None = None) -> tuple[bytes | None, list[str]]:
    """The JSON body with breakpoints added, or (None, []) to forward it unchanged."""
    try:
        new, placed = apply(json.loads(body), model, maybe_managed=b"cache_control" in body)
        if new is None:
            return None, []
        return json.dumps(new, ensure_ascii=False).encode("utf-8"), placed
    except Exception:          # never let an odd body (bad JSON, absurd nesting) fail the call: forward it as sent
        return None, []
