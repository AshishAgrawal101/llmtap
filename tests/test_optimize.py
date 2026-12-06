"""`llmtap optimize`: ranked savings from recorded traffic, all offline."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest

from llmtap import cli, optimize
from llmtap.models import Exchange, Usage
from llmtap.pricing import cost_usd
from llmtap.store import Store
from test_whatif import cache_session

BIG = "You are a careful assistant. " * 400                      # ~2,800 tokens


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("NO_COLOR", "1")
    for k in list(os.environ):
        if k.startswith("LLMTAP_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("LLMTAP_HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)


def _anth(ts: float, body: dict, inp: int = 3000, out: int = 50, **kw: Any) -> Exchange:
    model = body.get("model", "claude-sonnet-5-5")
    u = Usage(input_tokens=inp, output_tokens=out)
    return Exchange(ts=ts, provider="anthropic", style="anthropic", path="/v1/messages", model=model,
                    request_body=json.dumps(body), status=200, usage=u,
                    cost_usd=cost_usd(model, u, None, "anthropic"), **kw)


def _store(tmp_path: Path, exs: list[Exchange]) -> str:
    p = str(tmp_path / "o.db")
    s = Store(p)
    s.record_many(exs)
    s.close()
    return p


def _uncached(now: float, n: int = 6) -> list[Exchange]:
    return [_anth(now - 600 + i * 10, {"model": "claude-sonnet-5-5", "max_tokens": 50, "system": BIG,
                                        "messages": [{"role": "user", "content": f"question {i}"}]})
            for i in range(n)]


def test_uncached_prefix_is_a_free_win(tmp_path: Path) -> None:
    now = time.time()
    s = Store(_store(tmp_path, _uncached(now)))
    try:
        r = optimize.analyze(s, now - 86400, now=now)
    finally:
        s.close()
    ids = [f["id"] for f in r["free"]]
    assert ids[0] == "uncached_prefix" and r["calls"] == 6
    f = r["free"][0]
    assert f["usd"] > 0 and "--auto-cache" in f["fix"] and "6 Anthropic calls" in f["detail"]
    assert r["free_usd"] == pytest.approx(sum(x["usd"] for x in r["free"]), abs=1e-6)
    assert 0 < r["free_pct"] < 100
    assert f["per_month"] == pytest.approx(f["usd"] * 30, rel=0.01)       # one day of traffic -> x30


def test_cached_or_short_or_single_prompts_are_not_flagged(tmp_path: Path) -> None:
    now = time.time()
    managed = {"model": "claude-sonnet-5-5", "system": [{"type": "text", "text": BIG,
                                                         "cache_control": {"type": "ephemeral"}}],
               "messages": [{"role": "user", "content": "q"}]}
    short = {"model": "claude-sonnet-5-5", "system": "Be brief.", "messages": [{"role": "user", "content": "q"}]}
    exs = [_anth(now - i, managed) for i in range(3)] + [_anth(now - 10 - i, short) for i in range(3)]
    exs += _uncached(now, n=1)                                            # one call: nothing to reuse
    assert optimize.uncached_prefixes(exs) is None


def test_cache_misses_and_expiries() -> None:
    found = {f["id"]: f for f in optimize.cache_misses(cache_session())}
    assert set(found) == {"cache_misses", "cache_expiries"}
    assert "timestamp" in found["cache_misses"]["detail"] and "llmtap xray" in found["cache_misses"]["fix"]
    assert '"ttl": "1h"' in found["cache_expiries"]["fix"]


def test_unused_tools_need_tool_use_evidence() -> None:
    tools = [{"name": n, "description": "d" * 4000, "input_schema": {"type": "object"}} for n in ("read", "never")]
    hist = [{"role": "user", "content": "hi"},
            {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "read", "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}]
    body = {"model": "claude-sonnet-5-5", "tools": tools, "messages": hist}
    exs = [_anth(1000 + i, body) for i in range(25)]
    f = optimize.unused_tools(exs)
    assert f is not None and "never" in f["detail"] and "read" not in f["detail"].split(":")[-1]
    # no tool calls anywhere -> we can't tell, so say nothing
    quiet = [_anth(1000 + i, {**body, "messages": [{"role": "user", "content": "hi"}]}) for i in range(25)]
    assert optimize.unused_tools(quiet) is None
    assert optimize.unused_tools(exs[:5]) is None                          # too few requests to judge


def test_report_never_raises_and_renders(tmp_path: Path) -> None:
    now = time.time()
    s = Store(_store(tmp_path, []))
    try:
        empty = optimize.analyze(s, now - 86400, now=now)
    finally:
        s.close()
    assert empty["calls"] == 0 and empty["free"] == [] and empty["free_pct"] is None
    assert "No successful calls" in optimize.render_text(empty, "last 7d")

    class Broken:
        def iter_light(self, since: Any = None) -> Any:
            raise RuntimeError("db gone")
    assert optimize.analyze(Broken())["calls"] == 0


def test_cli_text_and_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = _store(tmp_path, _uncached(time.time()))
    assert cli.main(["optimize", "--db", db]) == 0
    out = capsys.readouterr().out
    assert "llmtap optimize" in out and "Turn on prompt caching" in out and "Free wins" in out
    assert cli.main(["optimize", "--db", db, "--since", "24h", "--json"]) == 0
    r = json.loads(capsys.readouterr().out)
    assert r["period"] and r["free"][0]["id"] == "uncached_prefix" and r["calls"] == 6


def test_overlapping_findings_never_exceed_spend(tmp_path: Path) -> None:
    now = time.time()
    same = {"model": "claude-sonnet-5-5", "max_tokens": 50, "system": BIG,
            "messages": [{"role": "user", "content": "the same question"}]}
    exs = [_anth(now - 600 + i, same) for i in range(8)]       # duplicates AND an uncached prefix
    s = Store(_store(tmp_path, exs))
    try:
        r = optimize.analyze(s, now - 86400, now=now)
    finally:
        s.close()
    assert {f["id"] for f in r["free"]} >= {"duplicates"}
    assert r["free_usd"] <= r["spent_usd"] + 1e-9 and r["free_pct"] <= 100


def test_auto_cached_calls_are_not_counted_again(tmp_path: Path) -> None:
    now = time.time()
    exs = _uncached(now)
    for e in exs:
        e.tags["auto_cache"] = "system"                  # llmtap already added the breakpoint on the wire
    assert optimize.uncached_prefixes(exs) is None


def test_idle_mcp_servers_are_named() -> None:
    def tool(n: str) -> dict:
        return {"name": n, "description": "d" * 4000, "input_schema": {"type": "object"}}
    tools = [tool("Read"), tool("mcp__github__create_issue"), tool("mcp__github__search_code"),
             tool("mcp__browser__click"), tool("mcp__jira__get")]
    hist = [{"role": "user", "content": "hi"},
            {"role": "assistant", "content": [{"type": "tool_use", "id": "a", "name": "Read", "input": {}},
                                              {"type": "tool_use", "id": "b", "name": "mcp__jira__get", "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": "ok"}]}]
    exs = [_anth(1000 + i, {"model": "claude-sonnet-5-5", "tools": tools, "messages": hist}) for i in range(25)]
    f = optimize.unused_tools(exs)
    assert f is not None and f["servers"] == ["browser", "github"]
    assert "browser and github MCP servers" in f["fix"] and "claude mcp remove browser" in f["fix"]


def test_max_requests_keeps_the_newest(tmp_path: Path) -> None:
    now = time.time()
    s = Store(_store(tmp_path, _uncached(now, n=6)))
    try:
        r = optimize.analyze(s, now - 86400, now=now, max_requests=4)
    finally:
        s.close()
    assert r["calls"] == 4 and r["capped"] is True


def test_report_and_stats_show_the_savings(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from llmtap import report
    db = _store(tmp_path, _uncached(time.time()))
    s = Store(db)
    try:
        d = report.build_report(s, time.time() - 86400)
    finally:
        s.close()
    html = report.render_html(d)
    assert "Ways to spend less" in html and "avoidable" in html and "--auto-cache" in html
    assert cli.main(["stats", "--db", db, "--since", "24h"]) == 0
    out = capsys.readouterr().out
    assert "avoidable: ~" in out and "llmtap optimize shows all of it" in out


def test_forced_tool_choice_counts_as_used() -> None:
    tools = [{"name": n, "description": "d" * 4000, "input_schema": {"type": "object"}} for n in ("read", "submit")]
    hist = [{"role": "user", "content": "hi"},
            {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "read", "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}]
    body = {"model": "claude-sonnet-5-5", "tools": tools, "messages": hist,
            "tool_choice": {"type": "tool", "name": "submit"}}
    assert optimize.unused_tools([_anth(1000 + i, body) for i in range(25)]) is None


def test_capped_header_and_untrusted_names(tmp_path: Path) -> None:
    now = time.time()
    s = Store(_store(tmp_path, _uncached(now, n=6)))
    try:
        r = optimize.analyze(s, now - 86400, now=now, max_requests=4)
    finally:
        s.close()
    assert "most recent 4 calls" in optimize.render_text(r, "last 24h")
    r["free"][0]["detail"] = "tool \x1b]0;pwned\x07 never called"
    out = optimize.render_text(r, "last 24h")
    assert "\x1b" not in out and "\x07" not in out


def test_auto_cache_summary_is_one_query(tmp_path: Path) -> None:
    now = time.time()
    exs = _uncached(now)
    for e in exs[:4]:
        e.tags["auto_cache"] = "system"
        e.usage.cache_read_tokens = 1000
    s = Store(_store(tmp_path, exs))
    try:
        assert s.auto_cache_summary(now - 86400) == (4, 4000)
        assert s.auto_cache_summary(now + 10) == (0, 0)
    finally:
        s.close()


def test_estimates_read_in_cents_and_long_details_wrap() -> None:
    assert optimize.approx_usd(0.798) == "$0.80" and optimize.approx_usd(1234.5) == "$1,234.50"
    assert optimize.approx_usd(0.0123) == "$0.0123"                         # small amounts keep their precision
    r = {"calls": 3, "capped": False, "spent_usd": 2.0, "days": 1.0, "free_usd": 0.798, "free_pct": 39.9,
         "free_per_month": 23.94, "tradeoffs": [],
         "free": [{"id": "x", "kind": "free", "title": "T", "usd": 0.798, "per_month": 23.94,
                   "detail": "word " * 60, "fix": "do it"}]}
    out = optimize.render_text(r, "last 7 days")
    assert "~$0.80" in out and "$0.7980" not in out
    assert max(len(line) for line in out.splitlines() if line.startswith("    word")) <= 110
    assert optimize.scope_label({**r, "capped": True}) == "in the latest 3 calls"
