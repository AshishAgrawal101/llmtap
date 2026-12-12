"""Import the session logs Claude Code keeps on disk, so llmtap can analyse runs it never proxied.

Claude Code writes one JSONL file per session under ``~/.claude/projects/<project>/`` (or under
``$CLAUDE_CONFIG_DIR/projects``). Every assistant turn in it carries the API's ``usage`` block, the
model, a timestamp and the session id. That is enough to rebuild what each call cost, but not what
was sent: the logs keep the conversation, not the request bodies. So imported calls show up in
``stats``, ``report``, ``ls`` and the dashboard, while ``xray``'s exact prompt diff still needs
``llmtap wrap``.

This is the only way to see spend for a Claude subscription login (Pro / Max), whose traffic llmtap
can't proxy. The cost shown for those is the API list price of the same usage, not a bill.

Cache rebuilds (a call that wrote its prompt to the cache again instead of reading it) are
classified from what the logs do record: an idle gap longer than the cache TTL, a model switch, a
compaction, or "prefix changed" when none of those explains it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

from . import pricing
from .models import Exchange, Usage

IMPORT_TAG = "import"           # tag key on every imported row; value names the source
SOURCE_CLAUDE_CODE = "claude-code"
_OUTPUT_TEXT_MAX = 4000         # characters of assistant text kept per call (for ls / show / search)
_REBUILD_MIN_TOKENS = 1024      # Anthropic's smallest cacheable prefix; smaller writes are noise
_TTL_5M_S = 300.0
_TTL_1H_S = 3600.0
_MSG_ID = re.compile(r'"id"\s*:\s*"(msg_[A-Za-z0-9_-]+)"')

CAUSE_IDLE = "idle gap longer than the cache TTL"
CAUSE_MODEL = "model switch"
CAUSE_COMPACT = "conversation compacted"
CAUSE_PREFIX = "prefix changed"


def claude_code_dirs() -> list[Path]:
    """Where Claude Code keeps session logs: ``$CLAUDE_CONFIG_DIR/projects`` and ``~/.claude/projects``."""
    out: list[Path] = []
    env = os.environ.get("CLAUDE_CONFIG_DIR", "")
    for base in ([Path(p) for p in env.split(os.pathsep) if p] if env else []) + [Path.home() / ".claude"]:
        d = base.expanduser() / "projects"
        if d not in out:
            out.append(d)
    return out


def find_logs(paths: Iterable[str | Path] | None = None) -> list[Path]:
    """Every ``*.jsonl`` under ``paths`` (files are taken as is), sorted; defaults to :func:`claude_code_dirs`."""
    roots = [Path(p).expanduser() for p in paths] if paths else claude_code_dirs()
    found: set[Path] = set()
    for root in roots:
        if root.is_file():
            found.add(root)
        elif root.is_dir():
            found.update(p for p in root.rglob("*.jsonl") if p.is_file())
    return sorted(found)


@dataclass
class Rebuild:
    """One call that wrote its prompt to the cache again instead of reading it."""
    exchange_id: str
    ts: float
    session: str
    cause: str
    tokens: int          # cache_creation tokens written by this call
    extra_usd: float     # what the write cost above reading the same tokens from cache
    gap_s: float


@dataclass
class ImportResult:
    """What :func:`import_claude_code` found, and what it did with it."""
    files: int = 0
    exchanges: list[Exchange] = field(default_factory=list)   # new or updated rows (deduplicated)
    new: int = 0                  # rows that weren't in the database before (the rest are refreshed)
    skipped_proxied: int = 0      # calls already in the database because they went through the proxy
    bad_lines: int = 0            # lines that weren't JSON
    rebuilds: list[Rebuild] = field(default_factory=list)

    @property
    def sessions(self) -> int:
        return len({e.tags.get("session", "") for e in self.exchanges})

    @property
    def cost_usd(self) -> float:
        return sum(e.cost_usd for e in self.exchanges)

    def by_model(self) -> list[tuple[str, int, float]]:
        """``(model, calls, cost)`` sorted by cost, highest first."""
        acc: dict[str, list[float]] = {}
        for e in self.exchanges:
            a = acc.setdefault(e.model or "unknown", [0, 0.0])
            a[0] += 1
            a[1] += e.cost_usd
        return sorted(((m, int(a[0]), float(a[1])) for m, a in acc.items()), key=lambda r: (-r[2], r[0]))

    def rebuild_causes(self) -> list[tuple[str, int, float]]:
        """``(cause, count, extra_usd)`` sorted by extra cost, highest first."""
        acc: dict[str, list[float]] = {}
        for r in self.rebuilds:
            a = acc.setdefault(r.cause, [0, 0.0])
            a[0] += 1
            a[1] += r.extra_usd
        return sorted(((c, int(a[0]), float(a[1])) for c, a in acc.items()), key=lambda r: (-r[2], r[0]))

    def to_json(self) -> dict[str, Any]:
        return {
            "files": self.files, "calls": len(self.exchanges), "new": self.new, "sessions": self.sessions,
            "cost_usd": round(self.cost_usd, 6), "skipped_proxied": self.skipped_proxied,
            "bad_lines": self.bad_lines,
            "by_model": [{"model": m, "calls": n, "cost_usd": round(c, 6)} for m, n, c in self.by_model()],
            "cache_rebuilds": [{"cause": c, "count": n, "extra_usd": round(u, 6)} for c, n, u in self.rebuild_causes()],
        }


def _parse_ts(s: Any) -> float | None:
    if not isinstance(s, str) or not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _int(v: Any) -> int:
    try:
        return max(int(v or 0), 0)
    except (TypeError, ValueError):
        return 0


def _usage(u: dict[str, Any]) -> Usage:
    cc = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
    stu = u.get("server_tool_use") if isinstance(u.get("server_tool_use"), dict) else {}
    return Usage(
        input_tokens=_int(u.get("input_tokens")),
        output_tokens=_int(u.get("output_tokens")),
        cache_read_tokens=_int(u.get("cache_read_input_tokens")),
        cache_write_tokens=_int(u.get("cache_creation_input_tokens")),
        cache_write_1h_tokens=_int(cc.get("ephemeral_1h_input_tokens")),
        speed=str(u.get("speed") or "") if u.get("speed") == "fast" else "",
        web_search_requests=_int(stu.get("web_search_requests")),
    )


def _row_id(source: str, msg_id: str, request_id: str) -> str:
    """Stable id, so importing the same log twice updates rows instead of adding them again."""
    return hashlib.sha256(f"{source}:{msg_id}:{request_id}".encode()).hexdigest()[:32]


@dataclass
class _Call:
    ex: Exchange
    chain: tuple[str, str]       # (log file, sidechain/agent) - one cached prompt prefix
    ttl_s: float
    compacted_before: bool
    texts: list[str] = field(default_factory=list)


def _iter_lines(path: Path, bad: list[int]) -> Iterator[dict[str, Any]]:
    try:
        fh = path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        return
    with fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                bad[0] += 1
                continue
            if isinstance(obj, dict):
                yield obj


def _is_compaction(obj: dict[str, Any]) -> bool:
    return (obj.get("type") == "system" and obj.get("subtype") == "compact_boundary") or bool(obj.get("isCompactSummary"))


def parse_claude_code(paths: Iterable[Path], since: float | None = None,
                      overrides: dict | None = None) -> tuple[list[_Call], int]:
    """Read Claude Code logs into calls (one per API request, deduplicated). Returns ``(calls, bad_lines)``."""
    calls: dict[str, _Call] = {}
    bad = [0]
    for path in paths:
        compacted = False
        for obj in _iter_lines(path, bad):
            if _is_compaction(obj):
                compacted = True
                continue
            if obj.get("type") != "assistant":
                continue
            msg = obj.get("message")
            if not isinstance(msg, dict) or not isinstance(msg.get("usage"), dict):
                continue
            model = msg.get("model")
            if not isinstance(model, str) or not model or model.startswith("<"):
                continue  # "<synthetic>": a local placeholder message, not an API call
            ts = _parse_ts(obj.get("timestamp"))
            if ts is None or (since is not None and ts < since):
                continue
            msg_id = str(msg.get("id") or "")
            req_id = str(obj.get("requestId") or "")
            if not msg_id and not req_id:
                continue
            rid = _row_id(SOURCE_CLAUDE_CODE, msg_id, req_id)
            text = "".join(str(b.get("text") or "") for b in (msg.get("content") or [])
                           if isinstance(b, dict) and b.get("type") == "text")
            call = calls.get(rid)
            if call is not None:  # Claude Code writes one line per content block of the same message
                if text:
                    call.texts.append(text)
                continue
            usage = _usage(msg["usage"])
            if usage.total() + usage.cache_read_tokens + usage.cache_write_tokens == 0:
                continue
            tags = {IMPORT_TAG: SOURCE_CLAUDE_CODE, "agent": "claude-code"}
            for key, field_name in (("session", "sessionId"), ("cwd", "cwd"), ("branch", "gitBranch"),
                                    ("cc_version", "version")):
                v = obj.get(field_name)
                if isinstance(v, str) and v:
                    tags[key] = v
            agent_id = str(obj.get("agentId") or "")
            if obj.get("isSidechain"):
                tags["subagent"] = agent_id or "1"
            if msg_id:
                tags["message_id"] = msg_id
            ex = Exchange(
                id=rid, ts=ts, provider="anthropic", style="anthropic", method="POST", path="/v1/messages",
                model=model, status=200, usage=usage, source="upstream", tags=tags,
                cost_usd=pricing.cost_usd(model, usage, overrides, style="anthropic"),
            )
            wrote_1h = usage.cache_write_1h_tokens > 0 or str(obj.get("promptCacheRequested") or "") == "1h"
            call = _Call(ex=ex, chain=(str(path), agent_id if obj.get("isSidechain") else ""),
                         ttl_s=_TTL_1H_S if wrote_1h else _TTL_5M_S, compacted_before=compacted)
            if text:
                call.texts.append(text)
            calls[rid] = call
            compacted = False
    out = sorted(calls.values(), key=lambda c: c.ex.ts)
    for c in out:
        c.ex.output_text = "\n".join(c.texts)[:_OUTPUT_TEXT_MAX]
    return out, bad[0]


def find_rebuilds(calls: list[_Call], overrides: dict | None = None) -> list[Rebuild]:
    """Calls (after the first of their prompt chain) that rebuilt a cache the previous call had.

    A rebuild writes at least ``_REBUILD_MIN_TOKENS`` and reads back less than half of the previous
    call's prompt. Its cause is the first that fits: compaction, model switch, idle gap past the TTL
    the previous call wrote with, otherwise "prefix changed" (the logs can't say what changed).
    """
    out: list[Rebuild] = []
    last: dict[tuple[str, str], _Call] = {}
    for c in sorted(calls, key=lambda c: c.ex.ts):
        prev = last.get(c.chain)
        last[c.chain] = c
        if prev is None:
            continue
        u, pu = c.ex.usage, prev.ex.usage
        prev_prompt = pu.input_tokens + pu.cache_read_tokens + pu.cache_write_tokens
        if u.cache_write_tokens < _REBUILD_MIN_TOKENS or u.cache_read_tokens * 2 >= prev_prompt:
            continue
        gap = c.ex.ts - prev.ex.ts
        if c.compacted_before:
            cause = CAUSE_COMPACT
        elif (c.ex.model or "") != (prev.ex.model or ""):
            cause = CAUSE_MODEL
        elif gap > prev.ttl_s:
            cause = CAUSE_IDLE
        else:
            cause = CAUSE_PREFIX
        price = pricing.price_for(c.ex.model, overrides)
        extra = 0.0
        if price:
            w1h = min(u.cache_write_1h_tokens, u.cache_write_tokens)
            write = (u.cache_write_tokens - w1h) * price["cache_write"] + w1h * price["input"] * 2.0
            extra = max(write - u.cache_write_tokens * price["cache_read"], 0.0) / 1_000_000
        out.append(Rebuild(exchange_id=c.ex.id, ts=c.ex.ts, session=c.ex.tags.get("session", ""), cause=cause,
                           tokens=u.cache_write_tokens, extra_usd=round(extra, 10), gap_s=gap))
    return out


def proxied_message_ids(store: Any, start: float, end: float) -> set[str]:
    """Anthropic message ids already recorded by the proxy between ``start`` and ``end``."""
    ids: set[str] = set()
    for body in store.anthropic_response_bodies(start, end):
        m = _MSG_ID.search(body or "")
        if m:
            ids.add(m.group(1))
    return ids


def import_claude_code(store: Any, paths: Iterable[str | Path] | None = None, since: float | None = None,
                       overrides: dict | None = None, dry_run: bool = False) -> ImportResult:
    """Import Claude Code session logs into ``store`` (unless ``dry_run``) and analyse cache rebuilds.

    Calls the proxy already recorded (same Anthropic message id) are skipped, so running Claude Code
    through ``llmtap wrap`` and importing its logs doesn't count the spend twice.
    """
    files = find_logs(paths)
    calls, bad = parse_claude_code(files, since=since, overrides=overrides)
    res = ImportResult(files=len(files), bad_lines=bad)
    if calls:
        seen = proxied_message_ids(store, calls[0].ex.ts - _TTL_1H_S, calls[-1].ex.ts + _TTL_1H_S)
        kept = [c for c in calls if c.ex.tags.get("message_id", "") not in seen]
        res.skipped_proxied = len(calls) - len(kept)
        res.exchanges = [c.ex for c in kept]
        res.rebuilds = find_rebuilds(kept, overrides)
        res.new = len(res.exchanges) - len(store.existing_ids([e.id for e in res.exchanges]))
        if not dry_run and res.exchanges:
            store.record_many(res.exchanges)
    return res
