"""Realistic synthetic traffic for `llmtap demo` (and the e2e tests).

Pure urllib client that talks to a running llmtap proxy: a mix of Anthropic / OpenAI calls,
streaming and non-streaming, several models, repeated prompts (cache hits), a prompt with a
leaked (fake) AWS key for the guard, and a burst of identical calls for the loop breaker.
Errors (429 / 409 / 400 / 5xx) are expected and swallowed.
"""
from __future__ import annotations

import json
import math
import random
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from llmtap.models import Exchange

FAKE_AWS_KEY = "AKIAIOSFODNN7EXAMPLE"

_PY_SNIPPET = '''def merge_intervals(intervals):
    intervals.sort()
    merged = [intervals[0]]
    for start, end in intervals[1:]:
        if start <= merged[-1][1]:
            merged[-1][1] = end
        else:
            merged.append([start, end])
    return merged'''

_INCIDENT = (
    "INC-4821 — 2026-10-28 14:02 UTC. Checkout API p99 latency rose from 180ms to 4.2s after deploy "
    "v2.31.0. Root cause: a new ORM eager-load on Order.line_items produced N+1 queries against the "
    "replica, saturating its connection pool (max 200). Mitigation: rollback at 14:37, pool size raised "
    "to 400. Impact: 35 minutes, ~3.1% of checkouts failed, est. revenue impact $48k. Follow-ups: add "
    "query-count assertions to CI, alert on replica pool saturation > 80%."
)

_WEATHER_TOOL = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Get the current weather for a city",
        "parameters": {
            "type": "object",
            "properties": {"city": {"type": "string"}, "unit": {"type": "string", "enum": ["celsius", "fahrenheit"]}},
            "required": ["city"],
        },
    },
}

_SEARCH_TOOL_ANTHROPIC = {
    "name": "search_docs",
    "description": "Full-text search over the internal engineering wiki",
    "input_schema": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
                     "required": ["query"]},
}


def _mcp_tool(name: str, desc: str, props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"name": name, "description": desc,
            "input_schema": {"type": "object", "properties": props, "required": required}}


_S = {"type": "string"}
_AGENT_TOOLS = [
    _mcp_tool("Read", "Read a file from the local filesystem. Supports line offsets and limits for large files; "
              "returns the content with line numbers. Use this before editing any file.",
              {"file_path": _S, "offset": {"type": "integer"}, "limit": {"type": "integer"}}, ["file_path"]),
    _mcp_tool("Edit", "Replace an exact string in a file. The old string must match exactly once, including "
              "indentation. Prefer small, targeted edits over rewriting whole files.",
              {"file_path": _S, "old_string": _S, "new_string": _S, "replace_all": {"type": "boolean"}},
              ["file_path", "old_string", "new_string"]),
    _mcp_tool("Bash", "Run a shell command and return stdout, stderr and the exit code. Commands time out after "
              "two minutes unless a longer timeout is given. Never run interactive commands.",
              {"command": _S, "timeout": {"type": "integer"}, "description": _S}, ["command"]),
    _mcp_tool("Grep", "Search file contents with a regular expression across the repository. Supports glob "
              "filters, file types, context lines and three output modes.",
              {"pattern": _S, "path": _S, "glob": _S, "output_mode": {"type": "string",
               "enum": ["content", "files_with_matches", "count"]}}, ["pattern"]),
] + [
    _mcp_tool(f"mcp__github__{n}", f"GitHub MCP server: {d} Requires a token with repo scope. Rate limits apply: "
              "5,000 requests per hour per token. Returns the raw GitHub REST API JSON payload.",
              {"owner": _S, "repo": _S, **extra}, ["owner", "repo"])
    for n, d, extra in [
        ("create_issue", "open a new issue with a title, body, labels and assignees.",
         {"title": _S, "body": _S, "labels": {"type": "array", "items": _S}}),
        ("create_pull_request", "open a pull request from a head branch into a base branch.",
         {"title": _S, "head": _S, "base": _S, "body": _S, "draft": {"type": "boolean"}}),
        ("search_code", "search code across GitHub with the code-search query syntax.", {"q": _S}),
        ("list_commits", "list commits on a branch, newest first, with pagination.",
         {"sha": _S, "per_page": {"type": "integer"}, "page": {"type": "integer"}}),
        ("get_pull_request_diff", "fetch the unified diff of a pull request.", {"pull_number": {"type": "integer"}}),
        ("add_issue_comment", "comment on an issue or pull request.", {"issue_number": {"type": "integer"}, "body": _S}),
    ]
] + [
    _mcp_tool(f"mcp__browser__{n}", f"Browser MCP server: {d} Operates on the active tab of a headless Chromium "
              "instance; screenshots are returned as base64 PNG.", props, req)
    for n, d, props, req in [
        ("navigate", "open a URL and wait for the load event.", {"url": _S}, ["url"]),
        ("click", "click the element matching a CSS selector.", {"selector": _S}, ["selector"]),
        ("screenshot", "capture the viewport or a single element.", {"selector": _S}, []),
        ("evaluate", "run JavaScript in the page and return the JSON result.", {"script": _S}, ["script"]),
    ]
]
_AGENT_SYSTEM = (
    "You are an autonomous coding agent working in the repository acme/billing. Follow the repository's "
    "CONTRIBUTING.md and keep changes minimal. Always run the test suite with `pytest -q` after an edit and read "
    "the full failure output before changing code again. Never commit secrets, never push to main, and ask before "
    "running destructive commands such as `git reset --hard` or `rm -rf`. Prefer small diffs, keep the existing "
    "style, and explain non-obvious changes in the commit message. " * 6
)


def _agent_call(turn: int, stamp: str) -> "Call":
    history = [_u("tests/test_billing.py::test_proration fails after the plan-change refactor. Fix it.")]
    if turn >= 2:
        history += [_a("I'll read the failing test and billing/proration.py first."),
                    _u("Here is the test output: AssertionError: assert Decimal('14.52') == Decimal('14.51')")]
    if turn >= 3:
        history += [_a("The rounding uses ROUND_HALF_UP on each line item; the old code rounded once at the end."),
                    _u("Apply the fix and run the suite again.")]
    system = [{"type": "text", "text": f"Current time: {stamp}\n\n" + _AGENT_SYSTEM,
               "cache_control": {"type": "ephemeral"}}]
    return Call("anthropic", "claude-sonnet-5-5", "coding-agent", messages=history, session="agent-run-42",
                extra={"system": system, "tools": _AGENT_TOOLS})


@dataclass
class Call:
    """One scripted request."""
    kind: str                      # "anthropic" | "chat" | "responses" | "embeddings"
    model: str
    feature: str
    messages: list[dict[str, Any]] = field(default_factory=list)
    system: str | None = None
    stream: bool = False
    max_tokens: int = 1024
    extra: dict[str, Any] = field(default_factory=dict)
    input: Any = None              # responses / embeddings input
    session: str = ""

    def path(self) -> str:
        return {"anthropic": "/v1/messages", "chat": "/v1/chat/completions",
                "responses": "/v1/responses", "embeddings": "/v1/embeddings"}[self.kind]

    def body(self) -> dict[str, Any]:
        if self.kind == "anthropic":
            b: dict[str, Any] = {"model": self.model, "max_tokens": self.max_tokens, "messages": self.messages}
            if self.system:
                b["system"] = self.system
        elif self.kind == "chat":
            msgs = ([{"role": "system", "content": self.system}] if self.system else []) + self.messages
            b = {"model": self.model, "messages": msgs}
            if self.stream:
                b["stream_options"] = {"include_usage": True}
        elif self.kind == "responses":
            b = {"model": self.model, "input": self.input}
            if self.system:
                b["instructions"] = self.system
        else:
            return {"model": self.model, "input": self.input}
        if self.stream:
            b["stream"] = True
        b.update(self.extra)
        return b

    def headers(self) -> dict[str, str]:
        h = {"content-type": "application/json", "user-agent": "llmtap-demo/0.1",
             "x-llmtap-tag-feature": self.feature}
        if self.session:
            h["x-llmtap-session"] = self.session
        if self.kind == "anthropic":
            h["x-api-key"] = "llmtap-demo-key"
            h["anthropic-version"] = "2023-06-01"
        else:
            h["authorization"] = "Bearer llmtap-demo-key"
        return h


def _u(text: str) -> dict[str, Any]:
    return {"role": "user", "content": text}


def _a(text: str) -> dict[str, Any]:
    return {"role": "assistant", "content": text}


def _script() -> tuple[list[Call], list[Call]]:
    """Return (ordered first pass, pool for repeats)."""
    code_review = Call("anthropic", "claude-sonnet-5-5", "code-review", stream=True,
                       system="You are a meticulous senior Python reviewer. Point out bugs first, then style.",
                       messages=[_u("Review this Python function for bugs and edge cases:\n\n" + _PY_SNIPPET)],
                       session="agent-run-17")
    incident = Call("chat", "gpt-5.2", "summarize",
                    system="You write crisp executive summaries for incident reports.",
                    messages=[_u("Summarize this incident report in 3 bullet points for the VP of Eng:\n\n" + _INCIDENT)])
    sql = Call("anthropic", "claude-haiku-5-5", "sql-assistant",
               system="You are a PostgreSQL expert. Return only SQL in a code block.",
               messages=[_u("Write a SQL query that returns the top 10 customers by lifetime revenue in 2026, "
                            "joining orders(id, customer_id, total_cents, created_at) with customers(id, name, "
                            "email), excluding refunded orders.")])
    translate = Call("chat", "gpt-5-mini", "i18n", stream=True,
                     system="Translate faithfully. Keep placeholders like {name} untouched.",
                     messages=[_u("Translate to Japanese: \"Hi {name}, your order has shipped and should arrive "
                                  "by Friday. Thanks for shopping with us!\"")])
    architecture = Call("anthropic", "claude-opus-5-5", "architecture", stream=True,
                        system="You are a staff engineer. Be concrete about trade-offs.",
                        messages=[_u("We're outgrowing a single Postgres instance at ~12k writes/sec. Options?"),
                                  _a("Main options: vertical scaling, read replicas + CQRS, partitioning, or "
                                     "sharding with Citus. What dominates your write load?"),
                                  _u("Mostly append-only event rows, 90% of reads hit the last 7 days. "
                                     "Should we partition by time or shard by tenant?")],
                        session="design-review")
    weather_tool = Call("chat", "gpt-5", "agent-tools",
                        system="You are a travel assistant. Use tools when you need live data.",
                        messages=[_u("Should I pack an umbrella for Lisbon tomorrow?")],
                        extra={"tools": [_WEATHER_TOOL], "tool_choice": "auto"}, session="agent-run-17")
    leaked = Call("anthropic", "claude-sonnet-5-5", "devops",
                  messages=[_u("Why does this deploy script fail with AccessDenied?\n\n"
                               f"export AWS_ACCESS_KEY_ID={FAKE_AWS_KEY}\n"
                               "aws s3 sync ./build s3://prod-web-assets --delete")])
    embed = Call("embeddings", "text-embedding-3-small", "rag-index",
                 input=["How do I rotate API keys?", "Rotating credentials without downtime",
                        "Quarterly OKR planning template"])
    unit_tests = Call("chat", "gpt-5-mini", "test-gen",
                      messages=[_u("Write pytest unit tests for merge_intervals covering empty input, "
                                   "touching intervals and unsorted input.\n\n" + _PY_SNIPPET)])
    commit_msg = Call("anthropic", "claude-haiku-5-5", "git-helper", stream=True,
                      system="Write conventional-commit messages. Max 72 chars in the subject.",
                      messages=[_u("Write a commit message for: switched session store from Redis to Postgres "
                                   "advisory locks, removed redis dependency, added migration 0042.")])
    wiki_search = Call("anthropic", "claude-sonnet-5-5", "support-bot",
                       system="You answer engineering questions using the internal wiki. Cite pages.",
                       messages=[_u("What's our on-call escalation policy for SEV-2 incidents?")],
                       extra={"tools": [_SEARCH_TOOL_ANTHROPIC]}, session="support-4412")
    responses_api = Call("responses", "gpt-5", "release-notes", stream=True,
                         system="You write friendly, scannable release notes.",
                         input="Draft release notes for v2.32: dark mode, 40% faster search, "
                               "fixed CSV export timezone bug, deprecated the v1 webhooks API.")
    regex = Call("chat", "gpt-5.2", "dev-tools",
                 messages=[_u("Give me a regex that matches ISO-8601 dates with optional time and timezone, "
                              "and explain each group.")])
    email = Call("anthropic", "claude-sonnet-5-5", "email-drafts",
                 messages=[_u("Draft a polite email to a customer explaining that their feature request "
                              "(SAML SSO for the Starter plan) is on our Q1 roadmap.")])
    classify = Call("chat", "gpt-5-mini", "triage", stream=True,
                    system="Classify support tickets into: billing, bug, feature_request, account, other. "
                           "Reply with JSON {\"label\":..., \"confidence\":...}.",
                    messages=[_u("Ticket #88123: 'I was charged twice for October and the invoice page "
                                 "shows a 500 error.'")])
    docstring = Call("anthropic", "claude-haiku-5-5", "docs",
                     messages=[_u("Write a Google-style docstring for merge_intervals:\n\n" + _PY_SNIPPET)])
    explain_k8s = Call("chat", "gpt-5", "dev-tools",
                       messages=[_u("Explain why my Kubernetes pod is in CrashLoopBackOff with exit code 137 "
                                    "and how to confirm it's an OOM kill.")])
    story_points = Call("anthropic", "claude-opus-5-5", "planning",
                        system="You are a pragmatic engineering manager.",
                        messages=[_u("Break the epic 'Usage-based billing' into 6-8 tickets with rough "
                                     "story-point estimates and dependencies.")])
    outage = Call("chat", "gpt-5.2", "summarize",
                  messages=[_u("Summarize the status page update (simulated upstream outage MOCK_ERROR_500)")])
    retry_loop = Call("chat", "gpt-5-mini", "agent-loop",
                      system="You are an autonomous coding agent.",
                      messages=[_u("The test tests/test_billing.py::test_proration still fails. "
                                   "Fix it and try again.")], session="agent-run-17")

    # a coding agent: turn 1 writes the prompt cache, turn 2 reads it, turn 3 misses it because the agent puts
    # the current time at the top of its system prompt (the classic cache killer the X-ray tab explains)
    agent1, agent2, agent3 = _agent_call(1, "14:02"), _agent_call(2, "14:02"), _agent_call(3, "14:07")
    first = [agent1, code_review, agent2, incident, agent3, sql, translate, architecture, weather_tool, leaked, embed,
             code_review, incident,                       # repeats -> cache hits
             retry_loop, retry_loop, retry_loop, retry_loop, retry_loop, retry_loop,  # runaway agent burst
             unit_tests, commit_msg, wiki_search, responses_api, regex, email, classify, docstring,
             explain_k8s, story_points, outage, sql, translate]
    pool = [code_review, incident, sql, translate, architecture, weather_tool, embed, unit_tests, commit_msg,
            wiki_search, responses_api, regex, email, classify, docstring, explain_k8s, story_points]
    return first, pool


# ------------------------------------------------------------------------------------------ demo history
# (model, provider/style, weight, feature, input-token median, output-token median, latency median ms, agent?)
_HIST_MIX = [
    ("claude-sonnet-5-5", "anthropic", 30, "coding-agent", 2400, 420, 4200, True),
    ("claude-sonnet-5-5", "anthropic", 8, "code-review", 1800, 600, 5200, False),
    ("claude-haiku-5-5", "anthropic", 14, "triage", 600, 120, 900, False),
    ("claude-opus-5-5", "anthropic", 3, "architecture", 5200, 1400, 14000, False),
    ("gpt-5-mini", "openai", 22, "support-bot", 900, 180, 1300, False),
    ("gpt-5.2", "openai", 9, "summarize", 2600, 380, 3600, False),
    ("gpt-5", "openai", 5, "agent-tools", 1500, 300, 4800, False),
    ("text-embedding-3-small", "openai", 9, "rag-index", 700, 0, 160, False),
]
_HIST_PROMPTS = {
    "coding-agent": ["Fix the failing test in tests/test_billing.py", "Refactor the invoice exporter to stream rows",
                     "Add retries with backoff to the webhook sender", "Why does the migration 0042 fail on Postgres 16?",
                     "Write tests for the proration edge cases", "Bump the SDK and fix the type errors"],
    "code-review": ["Review this diff for race conditions", "Review the new caching layer for stale reads"],
    "triage": ["Ticket #88123: charged twice for October", "Ticket #88190: export to CSV times out",
               "Ticket #88211: cannot reset 2FA"],
    "architecture": ["Design a multi-region failover for the billing service",
                     "Plan the split of the monolith's auth module"],
    "support-bot": ["How do I change my plan?", "Where can I download my invoices?", "Can I add a second admin?"],
    "summarize": ["Summarize INC-4821 for the status page", "Summarize this week's customer feedback"],
    "agent-tools": ["What's the weather in Lisbon for the offsite?", "Find the on-call engineer for payments"],
    "rag-index": ["chunk 1882 of the engineering wiki", "chunk 2210 of the API docs"],
}


def _hist_weight(ts: float, now: float) -> float:
    """Busier during working hours and on weekdays, and growing over the week."""
    lt = time.localtime(ts)
    hour = lt.tm_hour + lt.tm_min / 60
    day = 0.25 + 0.75 * math.exp(-((hour - 14.0) / 4.2) ** 2)
    if lt.tm_wday >= 5:
        day *= 0.35
    return day * (0.55 + 0.45 * (1 - (now - ts) / (7 * 86400)))


_AGENT_STEPS = [("Read", {"file_path": "billing/proration.py"}), ("Grep", {"pattern": "ROUND_HALF_UP"}),
                ("Bash", {"command": "pytest -q tests/test_billing.py"}), ("Edit", {"file_path": "billing/proration.py",
                 "old_string": "merged[-1][1] = end", "new_string": "merged[-1][1] = max(merged[-1][1], end)"})]


def _hist_agent_body(model: str, prompt: str, steps: list[tuple[str, dict, str]], stamp: str | None) -> dict[str, Any]:
    """A coding-agent request shaped like the real thing: a cached system prompt, tool definitions (the MCP ones
    never used), and the tool-use history so far."""
    msgs: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
    for i, (name, args, result) in enumerate(steps):
        tid = f"toolu_{i:03d}{sum(map(ord, prompt)) % 99991:05d}"
        msgs.append({"role": "assistant", "content": [{"type": "text", "text": f"Step {i + 1}: checking with {name}."},
                                                      {"type": "tool_use", "id": tid, "name": name, "input": args}]})
        msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": result}]})
    system = (f"Current time: {stamp}\n\n" if stamp else "") + _AGENT_SYSTEM
    return {"model": model, "max_tokens": 8192,
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "tools": _AGENT_TOOLS, "messages": msgs}


def _hist_agent_sessions(out: list[Exchange], now: float, rng: random.Random) -> None:
    """Make each coding-agent session a real conversation: calls seconds apart that grow turn by turn, so the prompt
    cache hits, expires after a coffee break, and misses all session long when the agent stamps the time into its
    system prompt."""
    from llmtap.pricing import cost_usd
    sessions: dict[str, list[Exchange]] = {}
    for ex in out:
        if ex.tags.get("feature") == "coding-agent" and ex.tags.get("session"):
            sessions.setdefault(ex.tags["session"], []).append(ex)
    for sid, calls in sessions.items():
        calls.sort(key=lambda e: e.ts)
        srng = random.Random(f"{sid}:{rng.random()}")
        prompt = srng.choice(_HIST_PROMPTS["coding-agent"])
        stamped = srng.random() < 0.12                       # this agent puts the current time in its system prompt
        steps = []
        for i in range(60):
            name, args = _AGENT_STEPS[srng.randrange(len(_AGENT_STEPS))]
            steps.append((name, args, f"{srng.randint(40, 400)} passed, {srng.randint(0, 3)} failed in "
                          f"{srng.uniform(2, 40):.2f}s" if name == "Bash" else _PY_SNIPPET * srng.randint(4, 12)))
        ts = calls[0].ts
        prev_ts: float | None = None
        for k, ex in enumerate(calls):
            if k:
                ts += srng.uniform(360, 1500) if srng.random() < 0.1 else srng.uniform(6, 75)   # break, or working
            ex.ts = min(ts, now - 90)
            body = _hist_agent_body(ex.model or "claude-sonnet-5-5", prompt, steps[: min(len(steps), 2 + 3 * k)],
                                    time.strftime("%H:%M", time.localtime(ex.ts)) if stamped else None)
            ex.request_body = json.dumps(body)
            if ex.source != "upstream" or ex.status != 200:
                continue
            prefix = len(ex.request_body) // 4
            u = ex.usage
            u.input_tokens = max(20, int(srng.lognormvariate(math.log(300), 0.5)))
            u.cache_read_tokens = u.cache_write_tokens = 0
            if prev_ts is None or stamped or ex.ts - prev_ts > 300:
                u.cache_write_tokens = prefix
            else:
                u.cache_read_tokens = prefix
            prev_ts = ex.ts
            ex.cost_usd = cost_usd(ex.model, u, style=ex.style)


def history(n: int, now: float | None = None, days: float = 7.0, seed: int = 4141) -> list[Exchange]:
    """``n`` synthetic exchanges spread over the past ``days`` (for ``llmtap demo --history``): a coding agent with big,
    mostly cached prompts, chat features, embeddings, cache hits, a few loops, rate limits and leaked keys."""
    from llmtap.models import Exchange, Usage
    from llmtap.pricing import cost_usd

    rng = random.Random(seed)
    now = time.time() if now is None else now
    weights = [m[2] for m in _HIST_MIX]
    out: list[Exchange] = []
    leaks = set(rng.sample(range(n), min(n, max(1, n // 1500)))) if n else set()
    while len(out) < n:
        ts = now - 90 - rng.random() * days * 86400
        if rng.random() > _hist_weight(ts, now):
            continue
        model, prov, _w, feature, in_med, out_med, lat_med, agent = rng.choices(_HIST_MIX, weights)[0]
        style = "anthropic" if prov == "anthropic" else "openai"
        prompt = rng.choice(_HIST_PROMPTS[feature])
        if not agent and feature != "rag-index" and rng.random() > 0.08:   # ~8% are exact repeats, like real traffic
            prompt = f"{prompt} (ref {rng.randint(10000, 99999)})"
        u = Usage(input_tokens=max(8, int(rng.lognormvariate(math.log(in_med), 0.55))),
                  output_tokens=0 if not out_med else max(5, int(rng.lognormvariate(math.log(out_med), 0.6))))
        if agent:                                   # long-running agent: most of the prompt comes from the cache
            prefix = int(rng.uniform(14000, 52000))
            if rng.random() < 0.13:
                u.cache_write_tokens = prefix       # a cache miss: the prefix is written again
            else:
                u.cache_read_tokens = prefix
        ex = Exchange(ts=ts, provider=prov, style=style, model=model, usage=u,
                      path="/v1/messages" if style == "anthropic" else
                      ("/v1/embeddings" if feature == "rag-index" else "/v1/chat/completions"),
                      tags={"feature": feature}, streamed=feature in ("coding-agent", "code-review", "support-bot"))
        if agent:
            ex.tags["session"] = f"agent-run-{int((now - ts) // 2400) + 1}"
        msgs = [{"role": "user", "content": prompt}]
        if not agent:
            ex.request_body = json.dumps({"model": model, "max_tokens": 4096, "messages": msgs} if style == "anthropic"
                                         else ({"model": model, "input": prompt} if feature == "rag-index"
                                               else {"model": model, "messages": msgs}))
        ex.output_text = "" if feature == "rag-index" else f"(demo) answer to: {prompt}"[:120]
        ex.latency_ms = max(40.0, rng.lognormvariate(math.log(lat_med), 0.45))
        ex.ttft_ms = min(ex.latency_ms, rng.uniform(250, 1400)) if ex.streamed else None
        r = rng.random()
        if agent and r < 0.11:
            r += 0.2                                # agents aren't served from llmtap's response cache
        full = cost_usd(model, u, style=style)
        if r < 0.11 and not agent:                  # served from llmtap's cache: free, and counted as saved
            ex.source, ex.status, ex.cost_usd, ex.saved_usd, ex.latency_ms = "cache", 200, 0.0, full, rng.uniform(1, 6)
            ex.ttft_ms = None
        elif r < 0.118:
            ex.source, ex.status, ex.error = "loop", 429, "llmtap: identical request repeated 4x in 60s (loop breaker)"
            ex.usage, ex.latency_ms = Usage(), rng.uniform(0.5, 2)
        elif r < 0.127:
            ex.status, ex.error, ex.usage = 429, "rate_limit_error: too many requests", Usage()
        elif r < 0.130:
            ex.status, ex.error, ex.usage = 500, "api_error: internal server error", Usage()
        else:
            ex.status, ex.cost_usd = 200, full
        if len(out) in leaks:
            ex.guard_findings = [{"kind": "aws_access_key", "path": "messages[0].content", "preview": "AKIA\u2026MPLE",
                                  "start": 0, "end": 0}]
            ex.request_body = ex.request_body.replace(prompt, prompt + " export AWS_ACCESS_KEY_ID=[REDACTED:aws_access_key]")
        out.append(ex)
    _hist_agent_sessions(out, now, rng)
    out.sort(key=lambda e: e.ts)
    return out


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # the proxy is local: ignore HTTP_PROXY


def send(base_url: str, call: Call, timeout: float = 30.0) -> tuple[int, bytes]:
    """Send one call through the proxy. Never raises; returns (status, body) — status 0 on connection error."""
    data = json.dumps(call.body()).encode("utf-8")
    req = urllib.request.Request(base_url.rstrip("/") + call.path(), data=data, method="POST",
                                 headers=call.headers())
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        try:
            body = e.read()
        except Exception:
            body = b""
        return e.code, body
    except Exception:
        return 0, b""


def generate_traffic(base_url: str, count: int = 40, delay_s: float = 0.3,
                     stop: threading.Event | None = None) -> None:
    """Send `count` realistic requests to the llmtap proxy at `base_url`, pausing ~delay_s between them."""
    first, pool = _script()
    rng = random.Random(4141)
    recent: list[tuple[float, int]] = []          # (time, id(call)) of every call in the last minute
    for i in range(count):
        if stop is not None and stop.is_set():
            return
        now = time.monotonic()
        recent = [(t, c) for t, c in recent if now - t < 70]
        if i < len(first):
            call = first[i]
        else:
            # random repeats are cache hits, not a runaway loop: at most 3 identical calls a minute (the demo's
            # loop breaker fires at 4); the scripted burst in `first` is the one meant to trip it
            ok = [c for c in pool if sum(1 for _, j in recent if j == id(c)) < 3]
            if not ok:                              # everything was just sent: skip a beat rather than loop
                if stop is not None:
                    if stop.wait(max(delay_s, 0.5)):
                        return
                else:
                    threading.Event().wait(max(delay_s, 0.5))
                continue
            call = rng.choice(ok)
        recent.append((now, id(call)))
        send(base_url, call)
        if delay_s > 0 and i < count - 1:
            pause = delay_s * rng.uniform(0.4, 1.6)
            if call.feature == "agent-loop":
                pause = delay_s * 0.15  # the runaway agent hammers quickly
            if stop is not None:
                if stop.wait(pause):
                    return
            else:
                threading.Event().wait(pause)
