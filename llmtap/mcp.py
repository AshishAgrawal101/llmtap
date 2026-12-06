"""`llmtap mcp`: a read-only MCP server over stdio, so an agent can ask what it has been spending.

Newline-delimited JSON-RPC 2.0 on stdin/stdout, no dependencies. Every tool reads the local llmtap database and
nothing else: no network calls, no writes, no keys. Register it with Claude Code:

    claude mcp add llmtap -- llmtap mcp
"""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Any, Callable, TextIO

from llmtap import __version__

PROTOCOL = "2025-06-18"
SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")

SETUP = """Register llmtap as an MCP server so your agent can see its own spend:

  claude mcp add llmtap -- llmtap mcp

Other MCP clients: run the command `llmtap mcp` over stdio. Tools (all read-only, local only):
  spend_summary     totals and the top models for a period
  recent_requests   the latest calls with model, cost and cache reads
  explain_request   token / cost breakdown of one call, and why its cache missed
  optimize          ranked ways to spend less, with the fix for each"""

_SINCE = {"type": "string", "description": "Period to look at, e.g. 1h, 24h, 7d, 30d or all. Default 24h."}

TOOLS: list[dict[str, Any]] = [
    {"name": "spend_summary",
     "description": "How much LLM traffic went through llmtap and what it cost: requests, tokens, dollars, cache "
                    "hits, errors and the most expensive models for a period.",
     "inputSchema": {"type": "object", "properties": {"since": _SINCE}}},
    {"name": "recent_requests",
     "description": "The most recent LLM calls llmtap recorded: id, time, model, status, tokens, cache reads and cost.",
     "inputSchema": {"type": "object", "properties": {
         "limit": {"type": "integer", "description": "How many (1-50). Default 10."},
         "model": {"type": "string", "description": "Only calls to this model."}}}},
    {"name": "explain_request",
     "description": "Where one call's tokens and dollars went (system prompt, tools, history, output) and, when "
                    "it missed the prompt cache, what changed since the previous call.",
     "inputSchema": {"type": "object", "properties": {
         "id": {"type": "string", "description": "Request id or a unique prefix (from recent_requests)."}},
         "required": ["id"]}},
    {"name": "optimize",
     "description": "Ranked ways to cut LLM spend found in the recorded traffic, each with dollars saved and the "
                    "exact fix: missing prompt caching, fixable cache misses, duplicate calls, unused tools, "
                    "cheaper models.",
     "inputSchema": {"type": "object", "properties": {
         "since": {**_SINCE, "description": "Period to analyse. Default 7d."}}}},
]


class ToolError(Exception):
    pass


def _since(args: dict, default: str) -> tuple[float | None, str]:
    from llmtap.cli import parse_since
    raw = str(args.get("since") or default).strip()
    try:
        return parse_since(raw), raw
    except ValueError as e:
        raise ToolError(str(e)) from None


class Server:
    def __init__(self, db_path: str, overrides: dict | None = None) -> None:
        self.db_path = db_path
        self.overrides = overrides or None

    # ------------------------------------------------------------------ data
    def _store(self) -> Any:
        from llmtap.store import Store
        if self.db_path != ":memory:" and not os.path.exists(self.db_path):
            raise ToolError("llmtap has no recorded traffic yet. Start it with `llmtap` (or `llmtap wrap -- <cmd>`) "
                            "and send some calls through it.")
        return Store(self.db_path)

    def spend_summary(self, args: dict) -> str:
        from llmtap.pricing import format_usd
        since, label = _since(args, "24h")
        store = self._store()
        try:
            s = store.stats(since, group_by="model")
        finally:
            store.close()
        lines = [f"llmtap spend, last {label}: {s['requests']:,} requests, {format_usd(s['cost_usd'])}",
                 f"tokens: {s['input_tokens']:,} in / {s['output_tokens']:,} out",
                 f"cache hits: {s['cache_hits']:,} (saved {format_usd(s['saved_usd'])}) · errors: {s['errors']:,}"
                 f" · blocked: {s['blocked']:,}"]
        top = [g for g in s["groups"] if g["key"]][:5]
        if top:
            lines.append("top models:")
            lines += [f"  {g['key']}: {g['requests']:,} requests, {format_usd(g['cost_usd'])}" for g in top]
        return "\n".join(lines)

    def recent_requests(self, args: dict) -> str:
        from llmtap.pricing import format_usd
        try:
            limit = max(1, min(50, int(args.get("limit") or 10)))
        except (TypeError, ValueError):
            raise ToolError("limit must be a number") from None
        store = self._store()
        try:
            rows = store.list(limit=limit, model=args.get("model") or None)
        finally:
            store.close()
        if not rows:
            return "No requests recorded yet."
        out = []
        for ex in rows:
            u = ex.usage
            when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ex.ts))
            cache = f", cache read {u.cache_read_tokens:,}" if u.cache_read_tokens else ""
            out.append(f"{ex.id[:12]}  {when}  {ex.model or '?'}  {ex.status} {ex.source}  "
                       f"{u.input_tokens:,} in / {u.output_tokens:,} out{cache}  {format_usd(ex.cost_usd)}")
        return "\n".join(out)

    def explain_request(self, args: dict) -> str:
        from llmtap import xray
        from llmtap.cli import _xray_prev
        rid = str(args.get("id") or "").strip()
        if not rid:
            raise ToolError("id is required")
        store = self._store()
        try:
            ex = store.get(rid)
            if ex is None:
                raise ToolError(f"no single request matches {rid!r}; use an id from recent_requests")
            prev = _xray_prev(store, ex)
        finally:
            store.close()
        return xray.render_xray_text(ex, color=False, prev=prev, overrides=self.overrides)

    def optimize(self, args: dict) -> str:
        from llmtap import optimize
        since, label = _since(args, "7d")
        store = self._store()
        try:
            r = optimize.analyze(store, since, self.overrides, max_requests=3000)
        finally:
            store.close()
        return optimize.render_text(r, f"last {label}" if since is not None else "all time")

    # ------------------------------------------------------------------ protocol
    def handle(self, msg: Any) -> dict | None:
        """One JSON-RPC message in, the response out (None for notifications)."""
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            return _error(msg.get("id") if isinstance(msg, dict) else None, -32600, "invalid request")
        mid, method = msg.get("id"), msg["method"]
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        if "id" not in msg:                         # a notification: never answered
            return None
        if method == "initialize":
            pv = params.get("protocolVersion")
            return _result(mid, {"protocolVersion": pv if pv in SUPPORTED_PROTOCOLS else PROTOCOL,
                                 "capabilities": {"tools": {"listChanged": False}},
                                 "serverInfo": {"name": "llmtap", "version": __version__},
                                 "instructions": "Read-only view of the LLM calls llmtap recorded on this machine."})
        if method == "ping":
            return _result(mid, {})
        if method == "tools/list":
            return _result(mid, {"tools": TOOLS})
        if method == "tools/call":
            name = params.get("name")
            fn: Callable[[dict], str] | None = (
                {t["name"]: getattr(self, t["name"]) for t in TOOLS}.get(name) if isinstance(name, str) else None)
            if fn is None:
                return _error(mid, -32602, f"unknown tool: {name!r}")
            args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
            try:
                text, is_error = fn(args), False
            except ToolError as e:
                text, is_error = str(e), True
            except Exception as e:                   # a broken db never kills the server
                text, is_error = f"llmtap error: {type(e).__name__}: {e}", True
            return _result(mid, {"content": [{"type": "text", "text": text}], "isError": is_error})
        return _error(mid, -32601, f"method not found: {method}")


def _result(mid: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def _safe_handle(server: "Server", msg: Any) -> dict | None:
    """Whatever a client sends, it gets an answer and the server keeps running."""
    try:
        return server.handle(msg)
    except Exception as e:
        if isinstance(msg, dict) and "id" not in msg:
            return None
        return _error(msg.get("id") if isinstance(msg, dict) else None, -32603, f"internal error: {type(e).__name__}")


def serve(db_path: str, overrides: dict | None = None, stdin: TextIO | None = None,
          stdout: TextIO | None = None) -> int:
    """Run until stdin closes. Only JSON-RPC goes to stdout; nothing else is ever printed there."""
    if stdin is None:                               # MCP is UTF-8 whatever the console code page says
        try:
            sys.stdin.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    inp = stdin or sys.stdin
    out = stdout or sys.stdout
    server = Server(db_path, overrides)
    for line in inp:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            resp: Any = _error(None, -32700, "parse error")
        else:
            if isinstance(msg, list):               # a batch
                resp = [r for r in (_safe_handle(server, m) for m in msg) if r is not None] or None
            else:
                resp = _safe_handle(server, msg)
        if resp is not None:
            out.write(json.dumps(resp, separators=(",", ":")) + "\n")
            out.flush()
    return 0
