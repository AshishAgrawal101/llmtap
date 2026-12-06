"""--auto-cache: prompt-cache breakpoints for Anthropic requests that set none."""
from __future__ import annotations

import json
from typing import Any

from llmtap import autocache
from test_vault import _call, _wait_rows

BIG_SYSTEM = "You are a careful assistant. " * 400          # ~2,800 tokens: above every model's minimum
HDRS = {"x-api-key": "sk-ant-test0123456789", "anthropic-version": "2023-06-01"}


def _req(system: Any = BIG_SYSTEM, msgs: list | None = None, **kw: Any) -> dict:
    return {"model": "claude-sonnet-5-5", "max_tokens": 16, "system": system,
            "messages": msgs or [{"role": "user", "content": "hi"}], **kw}


def _markers(obj: Any) -> int:
    return json.dumps(obj).count('"cache_control"')


# ------------------------------------------------------------------ the rewrite itself

def test_string_system_gets_a_breakpoint() -> None:
    new, placed = autocache.apply(_req())
    assert placed == ["system"] and new is not None
    assert new["system"] == [{"type": "text", "text": BIG_SYSTEM, "cache_control": {"type": "ephemeral"}}]
    assert new["messages"] == [{"role": "user", "content": "hi"}]        # single turn: tail left alone


def test_block_system_marks_last_block_and_keeps_the_rest() -> None:
    sysb = [{"type": "text", "text": BIG_SYSTEM}, {"type": "text", "text": "Be brief."}]
    new, placed = autocache.apply(_req(system=sysb))
    assert placed == ["system"] and new is not None
    assert "cache_control" not in new["system"][0] and new["system"][1]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in sysb[1]                                   # the input isn't mutated


def test_tools_marked_when_there_is_no_system() -> None:
    tools = [{"name": f"t{i}", "description": "x" * 2000, "input_schema": {"type": "object"}} for i in range(3)]
    new, placed = autocache.apply(_req(system=None, tools=tools))
    assert placed == ["tools"] and new is not None
    assert new["tools"][-1]["cache_control"] == {"type": "ephemeral"} and _markers(new["tools"]) == 1


def test_multi_turn_marks_the_conversation_tail() -> None:
    msgs = [{"role": "user", "content": "first"}, {"role": "assistant", "content": "ok"},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "done"}]}]
    new, placed = autocache.apply(_req(msgs=msgs))
    assert placed == ["system", "conversation"] and new is not None
    assert new["messages"][-1]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert _markers(new) == 2                                               # well under the limit of 4


def test_already_managed_requests_are_left_alone() -> None:
    sysb = [{"type": "text", "text": BIG_SYSTEM, "cache_control": {"type": "ephemeral"}}]
    assert autocache.apply(_req(system=sysb)) == (None, [])
    # a top-level automatic-caching field counts as managing it too
    assert autocache.apply({**_req(), "cache_control": {"type": "ephemeral"}}) == (None, [])


def test_short_prefixes_are_not_touched() -> None:
    assert autocache.apply(_req(system="Be brief.")) == (None, [])


def test_minimums_by_model() -> None:
    assert autocache.min_cacheable_tokens("claude-opus-5-5") == 512
    assert autocache.min_cacheable_tokens("claude-sonnet-5-5") == 512
    assert autocache.min_cacheable_tokens("claude-sonnet-5") == 1024
    assert autocache.min_cacheable_tokens("claude-opus-4-8") == 1024
    assert autocache.min_cacheable_tokens("claude-opus-4-7") == 2048
    assert autocache.min_cacheable_tokens("claude-opus-4-6") == 4096
    assert autocache.min_cacheable_tokens("claude-haiku-4-5") == 4096
    # ~600 tokens caches on a 5.x model, not on Haiku 4.5
    mid = "x" * 2400
    assert autocache.apply(_req(system=mid))[1] == ["system"]
    assert autocache.apply({**_req(system=mid), "model": "claude-haiku-4-5"}) == (None, [])


def test_bad_bodies_are_forwarded_unchanged() -> None:
    assert autocache.rewrite_body(b"not json") == (None, [])
    assert autocache.rewrite_body(b'{"model": "x"}') == (None, [])
    assert autocache.is_messages_call("POST", "/v1/messages")
    assert not autocache.is_messages_call("POST", "/v1/messages/count_tokens")
    assert not autocache.is_messages_call("GET", "/v1/messages")


# ------------------------------------------------------------------ through the proxy

def test_proxy_adds_breakpoints_only_when_on(tap: Any, mock_upstream: Any) -> None:
    t = tap()
    assert _call(t, "/v1/messages", _req(), HDRS)[0] == 200
    assert _markers(mock_upstream.requests[-1]["body"]) == 0                 # off by default

    t2 = tap(auto_cache=True)
    status, resp = _call(t2, "/v1/messages", _req(), HDRS)
    assert status == 200
    sent = mock_upstream.requests[-1]["body"]
    assert sent["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert resp["usage"]["cache_creation_input_tokens"] > 0                 # the mock wrote the prefix...
    assert _call(t2, "/v1/messages", _req(), HDRS)[1]["usage"]["cache_read_input_tokens"] > 0   # ...and read it

    rows = _wait_rows(t2, 2)
    assert all(r.tags.get("auto_cache") == "system" for r in rows)
    assert all('"cache_control"' not in r.request_body for r in rows)      # stored as the app sent it


def test_proxy_skips_openai_and_managed_requests(tap: Any, mock_upstream: Any) -> None:
    t = tap(auto_cache=True)
    managed = _req(system=[{"type": "text", "text": BIG_SYSTEM, "cache_control": {"type": "ephemeral", "ttl": "1h"}}])
    assert _call(t, "/v1/messages", managed, HDRS)[0] == 200
    assert mock_upstream.requests[-1]["body"] == managed                    # byte-for-byte what the app sent
    oai = {"model": "gpt-5.2", "messages": [{"role": "system", "content": BIG_SYSTEM},
                                            {"role": "user", "content": "hi"}]}
    assert _call(t, "/v1/chat/completions", oai, {"Authorization": "Bearer sk-x"})[0] == 200
    assert _markers(mock_upstream.requests[-1]["body"]) == 0


def test_old_haiku_ids_use_their_real_minimum() -> None:
    assert autocache.min_cacheable_tokens("claude-3-5-haiku-20241022") == 2048
    assert autocache.min_cacheable_tokens("claude-3-haiku-20240307") == 2048


def test_absurdly_nested_body_is_forwarded_unchanged() -> None:
    deep = b'{"model":"claude-sonnet-5-5","messages":' + b"[" * 100_000 + b"]" * 100_000 + b"}"
    assert autocache.rewrite_body(deep) == (None, [])


def test_auto_cache_failure_still_releases_the_budget(tap: Any, mock_upstream: Any, monkeypatch: Any) -> None:
    t = tap(auto_cache=True, budget_daily_usd=50.0)

    def boom(*a: Any, **k: Any) -> bool:
        raise RuntimeError("boom")
    monkeypatch.setattr(autocache, "is_messages_call", boom)
    _call(t, "/v1/messages", _req(), HDRS)                 # whatever the client gets, nothing stays reserved
    assert t.budget.in_flight_usd() == 0
