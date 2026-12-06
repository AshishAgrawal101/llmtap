"""`llmtap mcp`: the read-only stdio MCP server."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from llmtap import __version__, cli, mcp
from llmtap.store import Store
from test_optimize import _uncached


@pytest.fixture()
def db(tmp_path: Path) -> str:
    p = str(tmp_path / "m.db")
    s = Store(p)
    s.record_many(_uncached(time.time()))
    s.close()
    return p


def _rpc(db: str, *msgs: Any) -> list[dict]:
    inp = io.StringIO("".join((m if isinstance(m, str) else json.dumps(m)) + "\n" for m in msgs))
    out = io.StringIO()
    assert mcp.serve(db, None, stdin=inp, stdout=out) == 0
    return [json.loads(line) for line in out.getvalue().splitlines()]


def _call(db: str, name: str, **args: Any) -> dict:
    (r,) = _rpc(db, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
    return r["result"]


def test_handshake_and_tool_list(db: str) -> None:
    init, lst, pong = _rpc(db,
                           {"jsonrpc": "2.0", "id": 0, "method": "initialize",
                            "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                                       "clientInfo": {"name": "t", "version": "1"}}},
                           {"jsonrpc": "2.0", "method": "notifications/initialized"},    # no reply
                           {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                           {"jsonrpc": "2.0", "id": 2, "method": "ping"})
    assert init["id"] == 0 and init["result"]["protocolVersion"] == "2025-03-26"
    assert init["result"]["serverInfo"] == {"name": "llmtap", "version": __version__}
    assert "tools" in init["result"]["capabilities"]
    names = [t["name"] for t in lst["result"]["tools"]]
    assert names == ["spend_summary", "recent_requests", "explain_request", "optimize"]
    assert all(t["inputSchema"]["type"] == "object" for t in lst["result"]["tools"])
    assert pong == {"jsonrpc": "2.0", "id": 2, "result": {}}


def test_tools_read_the_db(db: str) -> None:
    s = _call(db, "spend_summary", since="24h")
    assert not s["isError"] and "6 requests" in s["content"][0]["text"] and "claude-sonnet-5-5" in s["content"][0]["text"]
    rec = _call(db, "recent_requests", limit=2)["content"][0]["text"].splitlines()
    assert len(rec) == 2 and all("claude-sonnet-5-5" in line for line in rec)
    rid = rec[0].split()[0]
    x = _call(db, "explain_request", id=rid)
    assert not x["isError"] and "system" in x["content"][0]["text"].lower()
    o = _call(db, "optimize")
    assert not o["isError"] and "Turn on prompt caching" in o["content"][0]["text"]


def test_tool_errors_are_reported_not_raised(db: str, tmp_path: Path) -> None:
    assert _call(db, "explain_request", id="zzzz")["isError"]
    assert _call(db, "explain_request")["isError"]
    assert _call(db, "spend_summary", since="banana")["isError"]
    missing = _call(str(tmp_path / "nope.db"), "spend_summary")
    assert missing["isError"] and "no recorded traffic" in missing["content"][0]["text"]
    assert not (tmp_path / "nope.db").exists()                          # never creates a database


def test_protocol_errors(db: str) -> None:
    bad_json, unknown_method, unknown_tool, invalid = _rpc(
        db, "{not json", {"jsonrpc": "2.0", "id": 5, "method": "resources/list"},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "rm_rf"}},
        {"id": 7, "method": "ping"})
    assert bad_json["error"]["code"] == -32700
    assert unknown_method["id"] == 5 and unknown_method["error"]["code"] == -32601
    assert unknown_tool["error"]["code"] == -32602
    assert invalid["error"]["code"] == -32600


def test_batch(db: str) -> None:
    (batch,) = _rpc(db, [{"jsonrpc": "2.0", "id": 1, "method": "ping"},
                         {"jsonrpc": "2.0", "method": "notifications/initialized"}])
    assert batch == [{"jsonrpc": "2.0", "id": 1, "result": {}}]


def test_setup_text(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["mcp", "--setup"]) == 0
    assert "claude mcp add llmtap -- llmtap mcp" in capsys.readouterr().out


def test_real_subprocess_speaks_only_json(db: str) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("LLMTAP_")}
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "spend_summary",
                                                                         "arguments": {"since": "all"}}}]
    p = subprocess.run([sys.executable, "-m", "llmtap", "mcp", "--db", db],
                       input="".join(json.dumps(m) + "\n" for m in msgs), capture_output=True, text=True,
                       timeout=60, env=env)
    assert p.returncode == 0, p.stderr
    lines = p.stdout.splitlines()
    assert len(lines) == 2 and all(json.loads(line)["jsonrpc"] == "2.0" for line in lines)
    assert "6 requests" in json.loads(lines[1])["result"]["content"][0]["text"]


def test_odd_input_never_kills_the_server(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    init, odd_name = _rpc(db,
                          {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {"protocolVersion": "1999-01-01"}},
                          {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": ["spend_summary"]}})
    assert init["result"]["protocolVersion"] == mcp.PROTOCOL          # unknown version -> the one we speak
    assert odd_name["error"]["code"] == -32602

    def boom(self: Any, msg: Any) -> Any:
        raise RuntimeError("bug")
    monkeypatch.setattr(mcp.Server, "handle", boom)
    crashed, after = _rpc(db, {"jsonrpc": "2.0", "id": 3, "method": "ping"},
                          {"jsonrpc": "2.0", "method": "notifications/initialized"},    # no reply, even now
                          {"jsonrpc": "2.0", "id": 4, "method": "ping"})
    assert crashed["id"] == 3 and crashed["error"]["code"] == -32603
    assert after["id"] == 4 and after["error"]["code"] == -32603        # still serving
