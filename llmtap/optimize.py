"""`llmtap optimize`: where your LLM spend can shrink, ranked by dollars, each with the exact fix.

Everything comes from what llmtap already recorded; no calls are made. Findings are split into

* **free wins**, which cost no quality: prompt caching that's off, cache misses with a fixable cause, cache
  expiries, identical requests repeated, and tool definitions that are sent on every call but never used;
* **trade-offs**, which need a quality check first: a cheaper model in the same family.

Each finding is ``{"id", "title", "usd", "detail", "fix", "kind": "free" | "tradeoff"}``. Dollar figures are what
the period's calls would have cost less; ``per_month`` scales them to 30 days of the same traffic.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import textwrap
import time
from typing import Any, Iterable

from llmtap import autocache
from llmtap.models import Exchange, Usage
from llmtap.pricing import cost_usd, format_usd

DAY = 86400.0


def _ok(ex: Exchange) -> bool:
    return ex.source == "upstream" and 200 <= int(ex.status or 0) < 300


def _json(text: str) -> Any:
    try:
        return json.loads(text) if text and text.lstrip().startswith("{") else None
    except (ValueError, TypeError):
        return None


def _price(model: str | None, usage: Usage, overrides: dict | None, style: str | None) -> float:
    try:
        return float(cost_usd(model, usage, overrides, style))
    except Exception:
        return 0.0


def approx_usd(x: float) -> str:
    """Estimates read better in cents: '$0.80', not '$0.7980'. Tiny amounts keep format_usd's precision."""
    x = float(x or 0.0)
    return f"${x:,.2f}" if abs(x) >= 0.1 else format_usd(x)


def scope_label(r: dict[str, Any], period: str = "") -> str:
    """'in the last 7 days', or 'in the latest 1,000 calls' when the scan stopped early."""
    if r.get("capped"):
        return f"in the latest {int(r.get('calls') or 0):,} calls"
    return f"in the {period}" if period else "in all recorded calls"


# ------------------------------------------------------------------------------------------------ findings

def _scan(exchanges: list[Exchange]) -> tuple[set[str], dict[str, dict[str, Any]]]:
    """One pass over the request bodies (each parsed once, nothing kept): the tool names the model called
    (history tool_use / tool_calls, and a forced tool_choice), and Anthropic calls that re-send the same
    system prompt + tools with no cache_control, grouped by that prefix."""
    called: set[str] = set()
    groups: dict[str, dict[str, Any]] = {}
    for ex in exchanges:
        req = _json(ex.request_body)
        if not isinstance(req, dict):
            continue
        called |= _called_tools(req)
        if ex.style != "anthropic" or ex.usage.cache_read_tokens or ex.tags.get(autocache.TAG):
            continue
        if "cache_control" in ex.request_body and autocache.has_cache_control(req):   # skip the walk if absent
            continue
        prefix = [req.get("tools") or [], req.get("system") or ""]
        tok = autocache.estimate_tokens(prefix)
        if tok < autocache.min_cacheable_tokens(ex.model):
            continue
        key = hashlib.sha256(json.dumps([ex.model, prefix], sort_keys=True).encode()).hexdigest()
        g = groups.setdefault(key, {"model": ex.model, "style": ex.style, "tokens": tok, "calls": 0})
        g["calls"] += 1
    return called, groups


def uncached_prefixes(exchanges: list[Exchange], overrides: dict | None = None,
                      scan: tuple[set[str], dict[str, dict[str, Any]]] | None = None) -> dict[str, Any] | None:
    """Anthropic calls that re-send the same system prompt + tools with no cache_control at all."""
    groups = (scan or _scan(exchanges))[1]
    usd = 0.0
    calls = 0
    biggest = 0
    for g in groups.values():
        if g["calls"] < 2:
            continue
        full = _price(g["model"], Usage(input_tokens=g["tokens"]), overrides, g["style"])
        read = _price(g["model"], Usage(cache_read_tokens=g["tokens"]), overrides, g["style"])
        write = _price(g["model"], Usage(cache_write_tokens=g["tokens"]), overrides, g["style"])
        # first call writes (pays the premium), every later one reads instead of paying full price
        saved = (g["calls"] - 1) * (full - read) - max(write - full, 0.0)
        if saved > 0:
            usd += saved
            calls += g["calls"]
            biggest = max(biggest, g["tokens"])
    if usd <= 0:
        return None
    return {"id": "uncached_prefix", "kind": "free", "title": "Turn on prompt caching", "usd": usd,
            "detail": f"{calls:,} Anthropic calls re-sent the same system prompt/tools (up to ~{biggest:,} tokens) "
                      "with no cache_control, paying full price every time",
            "fix": "llmtap wrap --auto-cache -- <your command>   (or add cache_control to your system prompt)"}


_MISS_FIX = {
    "system_changed": "keep timestamps, IDs and per-user text out of the system prompt (put them in the last "
                      "user message)",
    "tool_order_changed": "send tools in a fixed order (sort them by name, and sort keys inside each schema)",
    "tools_changed": "don't edit tool definitions mid-session",
}


def cache_misses(exchanges: list[Exchange], overrides: dict | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        from llmtap import whatif
        cs = whatif.cache_savings(exchanges, overrides, top=1)
    except Exception:
        return out
    if cs.get("fixable_usd", 0) > 0:
        causes = cs.get("fixable") or {}
        parts = []
        for cause, d in list(causes.items())[:3]:
            vol = f", {d['volatile']} a timestamp/ID" if d.get("volatile") else ""
            parts.append(f"{d['label']} ({d['count']}{vol})")
        top = (cs.get("top_fixable") or [{}])[0]
        first = next(iter(causes), "")
        fix = _MISS_FIX.get(first, "see what changed between the two requests")
        if top.get("id"):
            fix += f";  llmtap xray {str(top['id'])[:8]} shows the worst one"
        n = sum(d["count"] for d in causes.values())
        out.append({"id": "cache_misses", "kind": "free", "title": "Fix prompt-cache misses", "usd": cs["fixable_usd"],
                    "detail": f"{n} miss{'es' if n != 1 else ''}: " + "; ".join(parts), "fix": fix,
                    "example_id": str(top["id"]) if top.get("id") else None})
    exp = cs.get("expiries") or {}
    if exp.get("lost_usd", 0) > 0:
        out.append({"id": "cache_expiries", "kind": "free", "title": "Stop the cache expiring between calls",
                    "usd": exp["lost_usd"],
                    "detail": f"{exp['count']} call{'s' if exp['count'] != 1 else ''} came more than 5 minutes after "
                              "the previous one, after the cache had expired",
                    "fix": 'use cache_control {"type": "ephemeral", "ttl": "1h"} when calls are 5-60 minutes apart'})
    return out


def duplicates(store: Any, since: float | None) -> dict[str, Any] | None:
    try:
        from llmtap.report import find_waste
        w = find_waste(store, since)
    except Exception:
        return None
    if not w or w.get("savings_usd", 0) <= 0:
        return None
    return {"id": "duplicates", "kind": "free", "title": "Stop paying for identical requests", "usd": w["savings_usd"],
            "detail": f"{w['duplicate_requests']:,} calls repeated an earlier request exactly "
                      f"({w['duplicate_groups']:,} distinct prompts)",
            "fix": "llmtap wrap --cache -- <your command>   (while developing; serves repeats locally for $0)"}


def _called_tools(req: dict) -> set[str]:
    """Tool names the model called earlier in this conversation (Anthropic tool_use, OpenAI tool_calls)."""
    names: set[str] = set()
    for m in req.get("messages") or []:
        if not isinstance(m, dict) or m.get("role") != "assistant":
            continue
        content = m.get("content")
        if isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") in ("tool_use", "server_tool_use") and b.get("name"):
                    names.add(str(b["name"]))
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function") if isinstance(tc, dict) else None
            if isinstance(fn, dict) and fn.get("name"):
                names.add(str(fn["name"]))
    # a forced tool (structured extraction) is called in the response, which isn't in any later history
    tc = req.get("tool_choice")
    if isinstance(tc, dict):
        fn = tc.get("function")
        name = tc.get("name") or (fn.get("name") if isinstance(fn, dict) else None)   # Anthropic / OpenAI shape
        if isinstance(name, str) and name:
            names.add(name)
    return names


def unused_tools(exchanges: list[Exchange], overrides: dict | None = None, min_requests: int = 20,
                 scan: tuple[set[str], dict[str, dict[str, Any]]] | None = None) -> dict[str, Any] | None:
    """Tools defined on many calls that the model never called in any conversation of the period."""
    called = (scan or _scan(exchanges))[0]
    if not called:
        return None          # no tool use seen at all: can't tell unused tools from unrecorded history
    try:
        from llmtap import xray
        summary = xray.tool_bloat_summary(exchanges, overrides, top=10_000)
    except Exception:
        return None
    unused = [t for t in summary.get("top_tools") or []
              if t.get("name") not in called and int(t.get("requests") or 0) >= min_requests]
    usd = sum(float(t.get("usd") or 0) for t in unused)
    if not unused or usd <= 0:
        return None
    unused.sort(key=lambda t: -float(t.get("usd") or 0))
    names = ", ".join(str(t["name"]) for t in unused[:4]) + (f" and {len(unused) - 4} more" if len(unused) > 4 else "")
    tok = sum(int(t.get("avg_tokens") or 0) for t in unused)
    # MCP servers none of whose tools were ever called can be switched off as a whole
    by_server: dict[str, list[str]] = {}
    for t in summary.get("top_tools") or []:
        if t.get("server"):
            by_server.setdefault(str(t["server"]), []).append(str(t.get("name")))
    idle = sorted(s for s, names_ in by_server.items() if not any(n in called for n in names_))
    if idle:
        quoted = (" and ".join(idle) if len(idle) <= 2 else ", ".join(idle[:-1]) + " and " + idle[-1])
        one = len(idle) == 1
        fix = (f"turn off the {quoted} MCP server{'' if one else 's'} when you don't need "
               f"{'it' if one else 'them'}: no tool from {'it' if one else 'them'} was called "
               f"(Claude Code: claude mcp remove {idle[0]})")
    else:
        fix = "remove them from the request, or disable the MCP servers they come from"
    return {"id": "unused_tools", "kind": "free", "title": "Drop tools that are never called", "usd": usd,
            "detail": f"{len(unused)} tool definition{'s' if len(unused) != 1 else ''} (~{tok:,} tokens per request) "
                      f"were sent but never called: {names}",
            "fix": fix, "servers": idle}


def _family(model: str | None) -> str:
    m = (model or "").lower()
    for f in ("claude", "gpt", "gemini", "llama", "deepseek", "mistral"):
        if f in m:
            return f
    return m.split("-", 1)[0]


def cheaper_model(exchanges: list[Exchange], overrides: dict | None = None) -> dict[str, Any] | None:
    spend: dict[str, float] = {}
    for ex in exchanges:
        spend[_family(ex.model)] = spend.get(_family(ex.model), 0.0) + float(ex.cost_usd or 0)
    if not spend:
        return None
    fam = max(spend, key=lambda k: spend[k])
    try:
        from llmtap import whatif
        results = whatif.compare(exchanges, None, overrides)
    except Exception:
        return None
    best = None
    for r in results:
        if not r.get("ok") or _family(r.get("target")) != fam:
            continue
        saved = float(r.get("actual_usd") or 0) - float(r.get("whatif_usd") or 0)
        if saved > 0 and (best is None or saved > best[0]):
            best = (saved, r)
    if best is None:
        return None
    saved, r = best
    pct = 100 * saved / float(r["actual_usd"]) if r.get("actual_usd") else 0
    return {"id": "cheaper_model", "kind": "tradeoff", "title": f"Try {r['target']}", "usd": saved,
            "detail": f"the same calls repriced on {r['target']} would cost {pct:.0f}% less; check quality on "
                      "a sample first",
            "fix": f"llmtap whatif {r['target']}"}


# ------------------------------------------------------------------------------------------------ report

def analyze(store: Any, since: float | None = None, overrides: dict | None = None,
            now: float | None = None, max_requests: int | None = None) -> dict[str, Any]:
    """The full optimize report for the period. Never raises. ``max_requests`` keeps only the most recent N
    successful calls (the dashboard caps it so a huge history can't stall a page load)."""
    now = time.time() if now is None else now
    capped = False
    try:
        exchanges = []
        for e in store.iter_light(since):                 # newest first
            if not _ok(e):
                continue
            if max_requests is not None and len(exchanges) >= max_requests:
                capped = True
                break
            exchanges.append(e)
        exchanges.sort(key=lambda e: e.ts)
    except Exception:
        exchanges = []
    spent = sum(float(e.cost_usd or 0) for e in exchanges)
    first = exchanges[0].ts if exchanges else now
    days = max((now - (first if since is None or capped else since)) / DAY, 1.0)
    findings: list[dict[str, Any]] = []
    scan = _scan(exchanges)
    window = first if capped else since          # every finding covers the same calls when the history is capped
    for step in (lambda: [uncached_prefixes(exchanges, overrides, scan)], lambda: cache_misses(exchanges, overrides),
                 lambda: [duplicates(store, window)], lambda: [unused_tools(exchanges, overrides, scan=scan)],
                 lambda: [cheaper_model(exchanges, overrides)]):
        try:
            findings += [f for f in step() if f]
        except Exception:  # pragma: no cover - one broken analysis never hides the others
            continue
    free = sorted((f for f in findings if f["kind"] == "free"), key=lambda f: -float(f["usd"]))
    trade = sorted((f for f in findings if f["kind"] == "tradeoff"), key=lambda f: -float(f["usd"]))
    # Findings can overlap (a repeated request is also an uncached prefix): claim each dollar once, biggest first,
    # so the free wins never add up to more than was spent.
    left = spent
    for f in free:
        f["usd"] = max(min(float(f["usd"]), left), 0.0)
        left -= f["usd"]
    for f in trade:
        f["usd"] = min(float(f["usd"]), spent)
    free = [f for f in free if f["usd"] > 0]
    for f in free + trade:
        f["usd"] = round(f["usd"], 6)
        f["per_month"] = round(f["usd"] * 30 / days, 2)
    free_usd = sum(f["usd"] for f in free)
    return {"calls": len(exchanges), "capped": capped, "spent_usd": round(spent, 6), "days": round(days, 2),
            "free_usd": round(free_usd, 6), "free_pct": round(100 * free_usd / spent, 1) if spent > 0 else None,
            "free_per_month": round(free_usd * 30 / days, 2), "free": free, "tradeoffs": trade}


def render_text(r: dict[str, Any], period: str = "", color: bool = False) -> str:
    from llmtap import term

    def p(s: str, *styles: str) -> str:
        return term.paint(s, *styles, color=color) if styles else s

    scope = f"most recent {r['calls']:,} calls" if r.get("capped") else f"{period or 'all time'} · {r['calls']:,} calls"
    lines = [p(f"llmtap optimize · {scope} · {format_usd(r['spent_usd'])} spent", "bold"), ""]
    width = max(min(shutil.get_terminal_size((100, 24)).columns, 110) - 4, 40)

    def detail(text: str) -> list[str]:
        return ["    " + p(line, "dim") for line in textwrap.wrap(term.clean(text), width) or [""]]

    if not r["calls"]:
        lines.append("No successful calls recorded in that period. Run something through llmtap, or widen --since.")
        return chr(10).join(lines)
    if not r["free"] and not r["tradeoffs"]:
        lines.append(p("Nothing to fix: no repeated uncached prompts, fixable cache misses, duplicate requests or "
                       "unused tools found.", "green"))
        return chr(10).join(lines)
    if r["free"]:
        pct = f" ({r['free_pct']:.0f}% of spend)" if r.get("free_pct") is not None else ""
        lines.append(p(f"Free wins, no quality change: ~{approx_usd(r['free_usd'])}{pct}", "bold", "green"))
        for i, f in enumerate(r["free"], 1):
            lines.append(f" {i}. {f['title']:<38} {p('~' + approx_usd(f['usd']), 'bold')}")
            lines.extend(detail(f["detail"]))
            lines.append("    " + p("→ " + term.clean(f["fix"]), "cyan"))
        lines.append("")
    if r["tradeoffs"]:
        lines.append(p("Trade-offs, test quality first:", "bold", "yellow"))
        for f in r["tradeoffs"]:
            lines.append(f" - {f['title']:<38} {p('~' + approx_usd(f['usd']), 'bold')}")
            lines.extend(detail(f["detail"]))
            lines.append("    " + p("→ " + term.clean(f["fix"]), "cyan"))
        lines.append("")
    if r["free"]:
        lines.append(f"At this rate the free wins are worth ~{approx_usd(r['free_per_month'])} a month.")
    return chr(10).join(lines)


def findings_of(r: dict[str, Any]) -> Iterable[dict[str, Any]]:
    yield from r.get("free") or []
    yield from r.get("tradeoffs") or []
