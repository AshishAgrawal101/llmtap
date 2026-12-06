"""`llmtap scan` finds pattern secrets hidden in base64, hex and URL encoding."""
from __future__ import annotations

import base64
from urllib.parse import quote

from llmtap import scanfiles

KEY = "sk-ant-api03-" + "Zx8Kq2Lw9Rt4Yp7Vb3Nm6Jh1Gf5Dc0Sa" * 3 + "-AbCdEfGh"
ENV = f"ANTHROPIC_API_KEY={KEY}\nDEBUG=1\n"


def _kinds(text: str) -> list[tuple[str, str]]:
    return [(h.kind, h.preview) for h in scanfiles.scan_text(text, "f.txt")]


def test_base64_env_file() -> None:
    blob = base64.b64encode(ENV.encode()).decode()
    hits = scanfiles.scan_text(f'payload = "{blob}"\n', "f.txt")
    assert [h.kind for h in hits] == ["anthropic_key"]
    assert hits[0].preview.endswith("base64-encoded") and KEY not in hits[0].preview
    assert (hits[0].line, hits[0].col) == (1, 12)


def test_urlsafe_base64_hex_and_url() -> None:
    assert _kinds(base64.urlsafe_b64encode(ENV.encode()).decode().rstrip("="))[0][0] == "anthropic_key"
    hx = _kinds("x = " + KEY.encode().hex())
    assert hx and hx[0][0] == "anthropic_key" and hx[0][1].endswith("hex-encoded")
    url = _kinds("https://example.com/?q=" + quote(f"token={KEY}&x=1", safe=""))
    assert any(k == "anthropic_key" for k, _ in url)


def test_plain_key_is_reported_once() -> None:
    assert [k for k, _ in _kinds(f"key = {KEY}\n")] == ["anthropic_key"]


def test_noise_is_not_decoded_into_findings() -> None:
    noise = "\n".join([
        "commit 3f786850e387550fdab836ed7e6dc881de23001b",            # a SHA: hex that isn't text
        "data:image/png;base64," + base64.b64encode(bytes(range(256)) * 4).decode(),
        "AbstractSingletonProxyFactoryBeanConfigurationLoader",
        base64.b64encode(b"just an ordinary sentence with nothing secret in it").decode(),
        "path=%2Fhome%2Fuser%2Fproject%2Fsrc",
    ])
    assert scanfiles.scan_text(noise, "f.txt") == []


def test_allow_mark_and_placeholders() -> None:
    blob = base64.b64encode(ENV.encode()).decode()
    assert scanfiles.scan_text(f"{blob}  # llmtap:allow", "f.txt") == []
    ph = base64.b64encode(b"ANTHROPIC_API_KEY=llmtap-key-anthropic-0123456789abcdef").decode()
    assert scanfiles.scan_text(ph, "f.txt") == []


def test_long_runs_scan_in_linear_time() -> None:
    import time
    for text in ("a" * 40_000 + "%41", "Q" * 40_000 + "!", ("ab" * 30 + "%4") * 1_000):
        t = time.perf_counter()
        scanfiles.scan_text(text, "f.txt")
        assert time.perf_counter() - t < 1.0
    # a run still decodes when the escapes start mid-line
    assert any(enc == "URL" and t == "ABC" for _, enc, t in scanfiles._decoded_runs("x=%41%42%43&y"))
