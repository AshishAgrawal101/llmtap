"""`llmtap demo --history N`: a believable synthetic week, written in one transaction."""
from __future__ import annotations

import collections
import time
from pathlib import Path

from llmtap import cli
from llmtap.demo import history
from llmtap.store import Store


def test_history_shape_is_deterministic_and_plausible() -> None:
    now = time.time()
    h = history(3000, now=now)
    assert len(h) == 3000 and [e.ts for e in h] == sorted(e.ts for e in h)
    assert all(now - 7 * 86400 - 1 <= e.ts <= now - 89 for e in h)
    src = collections.Counter(e.source for e in h)
    assert src["upstream"] > 2400 and 150 < src["cache"] < 450 and 0 < src["loop"] < 60
    assert sum(1 for e in h if e.guard_findings) == 2
    assert sum(e.cost_usd for e in h) > 5 and all(e.cost_usd == 0 for e in h if e.source != "upstream" or e.status != 200)
    agents = [e for e in h if e.tags.get("feature") == "coding-agent" and e.status == 200]
    assert agents and all(e.usage.cache_read_tokens or e.usage.cache_write_tokens for e in agents)
    again = history(3000, now=now)
    assert [(e.model, round(e.cost_usd, 9)) for e in again] == [(e.model, round(e.cost_usd, 9)) for e in h]


def test_record_many_inserts_in_one_go(tmp_path: Path) -> None:
    st = Store(str(tmp_path / "h.db"))
    st.record_many(history(500))
    assert st.stats(since=0)["requests"] == 500
    st.close()


def test_demo_cli_history_flag() -> None:
    a = cli.build_parser().parse_args(["demo", "--history", "5000", "--no-open"])
    assert a.history == 5000


def test_agent_sessions_grow_like_real_conversations() -> None:
    import json
    from llmtap import optimize, xray
    h = history(3000, now=time.time())
    by_session: dict[str, list] = collections.defaultdict(list)
    for e in h:
        if e.tags.get("feature") == "coding-agent":
            by_session[e.tags["session"]].append(e)
    grown = 0
    for calls in by_session.values():
        msgs = [json.loads(e.request_body)["messages"] for e in sorted(calls, key=lambda e: e.ts)]
        for a, b in zip(msgs, msgs[1:]):
            assert b[: len(a)] == a                       # append-only, like a real agent loop
            grown += len(b) > len(a)
    assert grown > 100
    s = xray.summary_json([e for e in h if e.source == "upstream"], None)
    assert s["parts"]["history"]["share"] > 0.25 and s["parts"]["tools"]["share"] > 0.05
    causes = set((s.get("cache") or {}).get("by_cause") or {})
    assert {"ttl_expired", "system_changed"} <= causes
    found = {f["id"] for f in optimize.findings_of(optimize.analyze(_ListStore(h)))}
    assert {"unused_tools", "cache_expiries", "cache_misses", "duplicates"} <= found


class _ListStore:
    def __init__(self, items: list) -> None:
        self.items = items

    def iter_light(self, since: float | None = None):
        return iter(sorted(self.items, key=lambda e: -e.ts))
