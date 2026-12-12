"""Tests for llmtap.importer and `llmtap import`: Claude Code session logs -> exchanges."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

from llmtap import cli, importer, pricing
from llmtap.models import Exchange, Usage
from llmtap.store import Store

T0 = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp()


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.setenv("COLUMNS", "160")
    for k in list(os.environ):
        if k.startswith("LLMTAP_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("LLMTAP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("LLMTAP_VAULT_BACKEND", "memory")
    # Never read the developer's real ~/.claude: Path.home() uses HOME on POSIX and USERPROFILE on Windows.
    monkeypatch.setenv("HOME", str(tmp_path / "userhome"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "userhome"))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.chdir(tmp_path)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat().replace("+00:00", "Z")


def assistant(n: int, t: float, *, model: str = "claude-opus-4-5", inp: int = 3, out: int = 100,
              read: int = 0, write: int = 0, write_1h: int = 0, session: str = "sess-1",
              sidechain: bool = False, agent: str = "", text: str = "", blocks: int = 1,
              cache: str = "5m") -> list[dict[str, Any]]:
    """The lines Claude Code writes for one API response (one per content block, same usage)."""
    usage = {"input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": read,
             "cache_creation_input_tokens": write,
             "cache_creation": {"ephemeral_5m_input_tokens": write - write_1h, "ephemeral_1h_input_tokens": write_1h},
             "server_tool_use": {"web_search_requests": 0}, "service_tier": "standard", "speed": "standard"}
    lines = []
    for b in range(blocks):
        content = [{"type": "text", "text": f"{text}{b}" if text else ""}] if text else [{"type": "tool_use", "id": f"t{b}"}]
        row: dict[str, Any] = {
            "type": "assistant", "timestamp": _iso(t), "sessionId": session, "requestId": f"req_{n}",
            "uuid": f"u{n}-{b}", "isSidechain": sidechain, "cwd": "/work/app", "gitBranch": "main",
            "version": "2.1.0", "promptCacheRequested": cache,
            "message": {"id": f"msg_{n}", "model": model, "role": "assistant", "content": content, "usage": usage},
        }
        if agent:
            row["agentId"] = agent
        lines.append(row)
    return lines


def write_log(path: Path, rows: list[Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for r in rows:
            fh.write((r if isinstance(r, str) else json.dumps(r)) + "\n")
    return path


def flat(*groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for g in groups for row in g]


# ------------------------------------------------------------------------------ parsing

def test_one_row_per_api_call_with_cost_and_tags(tmp_path: Path) -> None:
    log = write_log(tmp_path / "p" / "s.jsonl", flat(
        [{"type": "user", "timestamp": _iso(T0), "message": {"role": "user", "content": "hi"}}],
        assistant(1, T0 + 1, read=0, write=20_000, text="hello", blocks=3),
        assistant(2, T0 + 5, read=20_000, write=500),
    ))
    calls, bad = importer.parse_claude_code([log])
    assert bad == 0
    assert [c.ex.tags["message_id"] for c in calls] == ["msg_1", "msg_2"]
    ex = calls[0].ex
    assert ex.provider == "anthropic" and ex.style == "anthropic" and ex.source == "upstream"
    assert ex.model == "claude-opus-4-5" and ex.status == 200 and ex.request_body == ""
    assert ex.usage.cache_write_tokens == 20_000 and ex.usage.input_tokens == 3
    assert ex.cost_usd == pytest.approx(pricing.cost_usd("claude-opus-4-5", ex.usage, style="anthropic"))
    assert ex.cost_usd > 0
    assert ex.output_text == "hello0\nhello1\nhello2"
    assert ex.tags["import"] == "claude-code" and ex.tags["session"] == "sess-1"
    assert ex.tags["cwd"] == "/work/app" and ex.tags["branch"] == "main"
    assert "subagent" not in ex.tags
    assert ex.ts == pytest.approx(T0 + 1)


def test_one_hour_cache_writes_are_priced_at_2x_input(tmp_path: Path) -> None:
    log = write_log(tmp_path / "s.jsonl", assistant(1, T0, write=10_000, write_1h=10_000, cache="1h"))
    (call,), _ = importer.parse_claude_code([log])
    assert call.ex.usage.cache_write_1h_tokens == 10_000
    price = pricing.price_for("claude-opus-4-5")
    assert price is not None
    expected = (3 * price["input"] + 10_000 * price["input"] * 2 + 100 * price["output"]) / 1_000_000
    assert call.ex.cost_usd == pytest.approx(expected)


def test_skips_synthetic_empty_and_broken_lines(tmp_path: Path) -> None:
    log = write_log(tmp_path / "s.jsonl", flat(
        assistant(1, T0, model="<synthetic>"),
        assistant(2, T0 + 1, inp=0, out=0),
        [{"type": "assistant", "timestamp": _iso(T0 + 2), "message": {"id": "msg_x", "model": "claude-opus-4-5"}}],
        [{"type": "assistant", "timestamp": "not a time", "requestId": "r",
          "message": {"id": "msg_y", "model": "claude-opus-4-5", "usage": {"output_tokens": 5}}}],
        ["{not json", "[]", ""],
        assistant(3, T0 + 3),
    ))
    calls, bad = importer.parse_claude_code([log])
    assert [c.ex.tags["message_id"] for c in calls] == ["msg_3"]
    assert bad == 1


def test_since_filters_old_calls(tmp_path: Path) -> None:
    log = write_log(tmp_path / "s.jsonl", flat(assistant(1, T0), assistant(2, T0 + 7200)))
    calls, _ = importer.parse_claude_code([log], since=T0 + 3600)
    assert [c.ex.tags["message_id"] for c in calls] == ["msg_2"]


def test_sidechain_calls_are_tagged_as_subagents(tmp_path: Path) -> None:
    log = write_log(tmp_path / "s" / "subagents" / "agent-a1.jsonl", assistant(1, T0, sidechain=True, agent="a1"))
    (call,), _ = importer.parse_claude_code([log])
    assert call.ex.tags["subagent"] == "a1"


def test_find_logs_walks_folders_and_config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    a = write_log(tmp_path / "cfg" / "projects" / "-w" / "s1.jsonl", assistant(1, T0))
    b = write_log(tmp_path / "cfg" / "projects" / "-w" / "s1" / "subagents" / "agent-x.jsonl", assistant(2, T0))
    write_log(tmp_path / "cfg" / "projects" / "-w" / "notes.txt", ["x"])
    home = write_log(tmp_path / "userhome" / ".claude" / "projects" / "-h" / "s2.jsonl", assistant(3, T0))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    assert importer.find_logs() == sorted([a, b, home])
    assert importer.find_logs([a]) == [a]
    assert importer.find_logs([tmp_path / "missing"]) == []


# ------------------------------------------------------------------------------ cache rebuilds

def _causes(rows: list[Any], tmp_path: Path) -> list[str]:
    log = write_log(tmp_path / "s.jsonl", rows)
    calls, _ = importer.parse_claude_code([log])
    return [r.cause for r in importer.find_rebuilds(calls)]


def test_no_rebuild_when_the_cache_is_read(tmp_path: Path) -> None:
    assert _causes(flat(assistant(1, T0, write=50_000), assistant(2, T0 + 30, read=50_000, write=2_000)), tmp_path) == []


def test_rebuild_after_idle_gap_past_ttl(tmp_path: Path) -> None:
    rows = flat(assistant(1, T0, write=50_000), assistant(2, T0 + 400, write=52_000))
    assert _causes(rows, tmp_path) == [importer.CAUSE_IDLE]


def test_one_hour_ttl_is_not_an_idle_miss_at_ten_minutes(tmp_path: Path) -> None:
    rows = flat(assistant(1, T0, write=50_000, write_1h=50_000, cache="1h"),
                assistant(2, T0 + 600, write=52_000, write_1h=52_000, cache="1h"))
    assert _causes(rows, tmp_path) == [importer.CAUSE_PREFIX]


def test_rebuild_after_model_switch(tmp_path: Path) -> None:
    rows = flat(assistant(1, T0, write=50_000), assistant(2, T0 + 20, model="claude-sonnet-4-5", write=50_000))
    assert _causes(rows, tmp_path) == [importer.CAUSE_MODEL]


def test_rebuild_after_compaction(tmp_path: Path) -> None:
    rows = flat(assistant(1, T0, write=80_000),
                [{"type": "system", "subtype": "compact_boundary", "timestamp": _iso(T0 + 10)}],
                assistant(2, T0 + 20, write=9_000))
    assert _causes(rows, tmp_path) == [importer.CAUSE_COMPACT]


def test_unexplained_rebuild_is_prefix_changed_and_priced(tmp_path: Path) -> None:
    log = write_log(tmp_path / "s.jsonl", flat(assistant(1, T0, write=50_000), assistant(2, T0 + 20, write=50_000)))
    calls, _ = importer.parse_claude_code([log])
    (rb,) = importer.find_rebuilds(calls)
    price = pricing.price_for("claude-opus-4-5")
    assert price is not None
    assert rb.cause == importer.CAUSE_PREFIX and rb.tokens == 50_000 and rb.gap_s == pytest.approx(20)
    assert rb.extra_usd == pytest.approx(50_000 * (price["cache_write"] - price["cache_read"]) / 1_000_000)


def test_small_writes_are_not_rebuilds(tmp_path: Path) -> None:
    assert _causes(flat(assistant(1, T0, write=800), assistant(2, T0 + 900, write=900)), tmp_path) == []


def test_subagents_keep_their_own_cache_chain(tmp_path: Path) -> None:
    main = write_log(tmp_path / "s.jsonl", flat(assistant(1, T0, write=60_000), assistant(3, T0 + 20, read=60_000)))
    sub = write_log(tmp_path / "s" / "subagents" / "agent-a.jsonl",
                    assistant(2, T0 + 10, write=8_000, sidechain=True, agent="a"))
    calls, _ = importer.parse_claude_code([main, sub])
    assert importer.find_rebuilds(calls) == []


# ------------------------------------------------------------------------------ store

def test_import_is_idempotent_and_skips_proxied_calls(tmp_path: Path) -> None:
    log = write_log(tmp_path / "s.jsonl", flat(assistant(1, T0, write=5_000), assistant(2, T0 + 5, read=5_000)))
    store = Store(":memory:")
    proxied = Exchange(ts=T0 + 5, provider="anthropic", style="anthropic", model="claude-opus-4-5", status=200,
                       response_body='event: message_start\ndata: {"type":"message_start","message":{"id":"msg_2"}}',
                       usage=Usage(input_tokens=3, output_tokens=100, cache_read_tokens=5_000), cost_usd=0.01)
    store.record(proxied)

    dry = importer.import_claude_code(store, [log], dry_run=True)
    assert len(dry.exchanges) == 1 and dry.skipped_proxied == 1 and dry.new == 1
    assert store.count() == 1

    first = importer.import_claude_code(store, [log])
    assert first.new == 1 and store.count() == 2
    again = importer.import_claude_code(store, [log])
    assert len(again.exchanges) == 1 and again.new == 0 and store.count() == 2
    store.close()


def test_imported_calls_do_not_spend_the_proxy_budget() -> None:
    store = Store(":memory:")
    store.record(Exchange(ts=T0, provider="anthropic", cost_usd=1.0))
    store.record(Exchange(ts=T0, provider="anthropic", cost_usd=5.0, tags={"import": "claude-code"}))
    assert store.spent_since(T0 - 1) == pytest.approx(1.0)
    assert store.stats(since=T0 - 1)["cost_usd"] == pytest.approx(6.0)
    store.close()


def test_result_summaries(tmp_path: Path) -> None:
    log = write_log(tmp_path / "s.jsonl", flat(
        assistant(1, T0, write=50_000), assistant(2, T0 + 400, write=50_000),
        assistant(3, T0 + 410, model="claude-haiku-4-5", session="sess-2")))
    res = importer.import_claude_code(Store(":memory:"), [log], dry_run=True)
    assert res.sessions == 2
    assert [m for m, _, _ in res.by_model()] == ["claude-opus-4-5", "claude-haiku-4-5"]
    assert res.rebuild_causes()[0][:2] == (importer.CAUSE_IDLE, 1)
    j = res.to_json()
    assert j["calls"] == 3 and j["sessions"] == 2 and j["cache_rebuilds"][0]["count"] == 1
    assert j["cost_usd"] == pytest.approx(res.cost_usd, abs=1e-6)


# ------------------------------------------------------------------------------ CLI

def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str]:
    code = cli.main(list(argv))
    return code, capsys.readouterr().out


def test_cli_import_text_then_ls_show_stats_xray(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_log(tmp_path / "userhome" / ".claude" / "projects" / "-w" / "s.jsonl",
              flat(assistant(1, T0, write=50_000, text="done"), assistant(2, T0 + 20, write=50_000)))
    db = str(tmp_path / "t.db")
    code, out = run(capsys, "import", "--db", db)
    assert code == 0
    assert "imported 2 calls from 1 Claude Code session(s)" in out and "all new" in out
    assert "claude-opus-4-5" in out and "cache rebuilds: 1" in out and importer.CAUSE_PREFIX in out
    assert "llmtap wrap" in out

    code, out = run(capsys, "import", "claude-code", "--db", db)
    assert code == 0 and "0 new" in out

    code, out = run(capsys, "ls", "--db", db)
    assert code == 0 and "LOG" in out

    eid = Store(db).list(limit=1)[0].id
    code, out = run(capsys, "show", eid[:8], "--db", db)
    assert code == 0 and "imported from claude-code logs" in out

    code, out = run(capsys, "stats", "--db", db, "--json")
    assert code == 0 and json.loads(out)["requests"] == 2

    code, out = run(capsys, "xray", "--db", db, "--since", "all")
    assert code == 0 and "2 imported call(s)" in out


def test_cli_import_json_and_explicit_path(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    log = write_log(tmp_path / "elsewhere" / "s.jsonl", assistant(1, T0, write=2_000))
    db = str(tmp_path / "t.db")
    code, out = run(capsys, "import", "claude-code", str(log.parent), "--db", db, "--dry-run", "--json")
    assert code == 0
    j = json.loads(out)
    assert j["dry_run"] is True and j["calls"] == 1 and j["files"] == 1
    assert Store(db).count() == 0


def test_cli_import_with_no_logs(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, "import", "--db", str(tmp_path / "t.db"))
    assert code == 0 and "no Claude Code session logs found" in out


def test_import_is_listed_in_help(capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(capsys, "--help")
    assert code == 0 and "import" in out
