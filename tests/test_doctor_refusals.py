"""`llmtap doctor` counts real-key refusals from the local history (no telemetry)."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from llmtap import doctor
from llmtap.config import Config
from llmtap.vault import Vault
from test_vault import _call, _wait_rows

BODY = {"model": "claude-sonnet-5-5", "max_tokens": 16, "messages": [{"role": "user", "content": "hi"}]}
REAL = {"x-api-key": "sk-ant-own0123456789", "anthropic-version": "2023-06-01"}
PLACEHOLDER = {"x-api-key": "llmtap-key-anthropic", "anthropic-version": "2023-06-01"}


def test_refusals_counted_from_local_history(vtap: Any, vault: Vault, tmp_path: Path, mock_upstream: Any) -> None:
    db = tmp_path / "llmtap.db"
    vault.add("anthropic", "anthropic", "sk-ant-" + "test" + "0123456789abcdefANTH")
    t = vtap(db_path=str(db))
    assert _call(t, "/v1/messages", BODY, REAL)[1]["error"]["type"] == "llmtap_real_key_refused"
    assert _call(t, "/v1/messages", BODY, REAL)[0] == 403
    assert _call(t, "/v1/messages", BODY, PLACEHOLDER)[0] == 200      # an allowed call is not counted
    assert len(_wait_rows(t, 3)) == 3

    c = doctor.check_real_key_refusals(Config(db_path=str(db)))
    assert c is not None and c.level == doctor.WARN
    assert c.title == "Real-key refusals in the last 30 days: 2"
    assert c.detail.startswith("anthropic 2; last ")
    assert "llmtap wrap" in c.hint and "--allow-real-keys" in c.hint
    assert "sk-ant-own" not in c.title + c.detail + c.hint            # never prints a key

    # outside the 30-day window they no longer count
    later = doctor.check_real_key_refusals(Config(db_path=str(db)), now=time.time() + 31 * 86400)
    assert later is not None and later.level == doctor.INFO and later.title.endswith(": 0")


def test_no_refusals_is_info(vtap: Any, vault: Vault, tmp_path: Path, mock_upstream: Any) -> None:
    db = tmp_path / "llmtap.db"
    vault.add("anthropic", "anthropic", "sk-ant-" + "test" + "0123456789abcdefANTH")
    t = vtap(db_path=str(db))
    assert _call(t, "/v1/messages", BODY, PLACEHOLDER)[0] == 200
    _wait_rows(t, 1)
    c = doctor.check_real_key_refusals(Config(db_path=str(db)))
    assert c is not None and c.level == doctor.INFO and c.title.endswith(": 0")


def test_skipped_without_history(tmp_path: Path) -> None:
    assert doctor.check_real_key_refusals(Config(db_path=":memory:")) is None
    assert doctor.check_real_key_refusals(Config(db_path=str(tmp_path / "missing.db"))) is None
