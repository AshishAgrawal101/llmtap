"""``llmtap scan``: find secrets in files and folders, for pre-commit hooks and CI.

Two detectors run on every file:

* the guard's patterns (provider key shapes, private keys, ``password = ...``), the same ones the proxy uses;
* an exact match for *your own* secrets (values from ``.env`` files, keys stored with ``llmtap keys add``,
  canaries, and secret-looking environment variables such as CI secrets), in every encoding the leak tripwire
  knows: plain, JSON-escaped, URL-encoded, hex and base64. Pattern scanners miss a key once it is base64-encoded
  inside a recorded request; this does not.

Nothing here ever prints or returns a secret value: hits carry a masked preview or the secret's source name.
"""
from __future__ import annotations

import base64
import binascii
import fnmatch
import os
import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping

from llmtap import guard
from llmtap.egress import Tripwire, _label, default_env_files, secretish

SKIP_DIRS = frozenset({".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__", ".tox", ".nox",
                       ".mypy_cache", ".pytest_cache", ".ruff_cache", ".eggs", "site-packages"})
MAX_SIZE = 5 * 1024 * 1024
ALLOW_MARK = "llmtap:allow"
_PLACEHOLDER_PREFIXES = ("llmtap-key-", "llmtap-replay-fake-key")
# AWS's own documentation keys appear in thousands of READMEs and tests; an ellipsis marks a placeholder
_DOC_EXAMPLES = ("AKIAIOSFODNN7EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "...", "…")


@dataclass
class Hit:
    """One finding. ``line`` is 0 when the secret was only found after decoding (no exact position)."""
    file: str
    line: int
    col: int
    kind: str
    preview: str
    source: str = ""       # for your own secrets: where it comes from ("OPENAI_API_KEY from .env"), never the value

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Result:
    hits: list[Hit] = field(default_factory=list)
    files: int = 0                      # files scanned
    skipped: int = 0                    # binary, too large, excluded, or a secrets source itself
    own_secrets: int = 0                # how many of your own secrets were checked for
    errors: list[str] = field(default_factory=list)


def env_var_secrets(environ: Mapping[str, str] | None = None) -> list[tuple[str, str]]:
    """Secret-looking environment variables (CI secrets mapped into the job), as ``(label, value)``."""
    env = os.environ if environ is None else environ
    out = []
    for name, value in env.items():
        if not value or value.startswith(_PLACEHOLDER_PREFIXES):
            continue
        if secretish(name, value):
            out.append((f"{_label(name)} from the environment", value))
    return sorted(out)


def _default_vault() -> Any:
    from llmtap.vault import Vault
    return Vault()


def make_tripwire(env_files: Iterable[Path] | None = None, use_env: bool = True,
                  vault: Any = _default_vault, environ: Mapping[str, str] | None = None) -> Tripwire:
    files = list(default_env_files() if env_files is None else env_files)
    extra = env_var_secrets(environ) if use_env else []
    return Tripwire(files, vault=vault, extra=extra, refresh_s=3600)


# ------------------------------------------------------------------------------------------------ file listing

def _git(root: Path, *args: str) -> list[str] | None:
    try:
        r = subprocess.run(["git", "-C", str(root), "ls-files", "-z", *args], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return [p for p in r.stdout.decode("utf-8", "surrogateescape").split("\0") if p]


def _skip_dir(name: str) -> bool:
    return name in SKIP_DIRS or name.endswith(".egg-info")


def _walk(root: Path) -> Iterator[str]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not _skip_dir(d)
                             and not (Path(dirpath) / d / "pyvenv.cfg").is_file())   # any virtualenv
        rel = Path(dirpath).relative_to(root)
        for f in sorted(filenames):
            yield (rel / f).as_posix()


def list_dir(root: Path, all_files: bool = False) -> tuple[list[str], set[str]]:
    """Files under ``root`` (relative, posix) and the subset git tracks.

    In a git work tree: tracked plus untracked-but-not-ignored files (what could be committed). Elsewhere, or
    with ``all_files``: every file, minus dependency and cache folders."""
    if not all_files:
        files = _git(root, "-co", "--exclude-standard")
        if files:
            tracked = set(_git(root) or [])
            # untracked dependency folders that nobody added to .gitignore (a stray venv): not your code
            venvs = tuple(f[: -len("pyvenv.cfg")] for f in files if f not in tracked
                          and (f == "pyvenv.cfg" or f.endswith("/pyvenv.cfg")))
            keep = [f for f in files if f in tracked or not (
                any(_skip_dir(part) for part in f.split("/")[:-1]) or (venvs and f.startswith(venvs)))]
            return sorted(set(keep)), tracked
    return list(_walk(root)), set()


# ---------------------------------------------------------------------------------------------------- scanning

def _decode(raw: bytes) -> str:
    # UTF-16 with a BOM (Windows PowerShell's `>`) would otherwise hide every secret behind NULs
    utf16 = raw.startswith((b"\xff\xfe", b"\xfe\xff"))
    text = raw.decode("utf-16" if utf16 else "utf-8-sig", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def is_binary(raw: bytes) -> bool:
    return b"\0" in raw[:8192] and not raw.startswith((b"\xff\xfe", b"\xfe\xff"))


def line_col(text: str, offset: int) -> tuple[int, int]:
    line = text.count("\n", 0, offset) + 1
    col = offset - (text.rfind("\n", 0, offset) + 1) + 1
    return line, col


def _line_text(text: str, offset: int) -> str:
    s = text.rfind("\n", 0, offset) + 1
    e = text.find("\n", offset)
    return text[s:] if e < 0 else text[s:e]


_B64_RUN = re.compile(r"[A-Za-z0-9+/_-]{24,}={0,2}")
_HEX_RUN = re.compile(r"(?<![0-9A-Fa-f])(?:[0-9A-Fa-f]{2}){20,}(?![0-9A-Fa-f])")
# Only starts at the beginning of a run: without the lookbehind a long run with too few escapes is rescanned
# from every position in it, which is quadratic.
_URL_RUN = re.compile(r"(?<![A-Za-z0-9._~+\-%])[A-Za-z0-9._~+\-]*(?:%[0-9A-Fa-f]{2}[A-Za-z0-9._~+\-]*){3,}")
_HEX_ONLY = re.compile(r"[0-9A-Fa-f]+")
_MAX_DECODED_RUNS = 2000


def _printable(raw: bytes) -> str | None:
    """``raw`` as text if it is UTF-8 and almost all printable (decoded images, hashes and noise are not)."""
    try:
        t = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if len(t) < 8:
        return None
    ok = sum(1 for ch in t if ch.isprintable() or ch in "\r\n\t")
    return t if ok >= 0.95 * len(t) else None


def _decoded_runs(text: str) -> Iterator[tuple[int, str, str]]:
    """(offset, encoding, decoded text) for every base64 / hex / URL-encoded run that decodes to readable text."""
    n = 0
    for m in _HEX_RUN.finditer(text):
        t = _printable(bytes.fromhex(m.group()))
        if t is not None:
            n += 1
            yield m.start(), "hex", t
    for m in _B64_RUN.finditer(text):
        run = m.group()
        if n >= _MAX_DECODED_RUNS:
            return
        if _HEX_ONLY.fullmatch(run):
            continue                      # handled as hex above
        core = run.rstrip("=")
        alt = "-" in core or "_" in core
        try:
            raw = (base64.urlsafe_b64decode if alt else base64.b64decode)(core + "=" * (-len(core) % 4))
        except (binascii.Error, ValueError):
            continue
        t = _printable(raw)
        if t is not None:
            n += 1
            yield m.start(), "base64", t
    if "%" in text:
        from urllib.parse import unquote_plus
        for m in _URL_RUN.finditer(text):
            t = unquote_plus(m.group())
            if t != m.group():
                yield m.start(), "URL", t


def scan_text(text: str, label: str, tripwire: Tripwire | None = None, pii: bool = False) -> list[Hit]:
    hits: list[Hit] = []
    spans: list[tuple[int, int]] = []
    if tripwire is not None:
        for leak in tripwire.scan(text.encode("utf-8")):
            pos, flen = -1, 0
            for form in leak.forms:
                i = text.find(form) if form else -1
                if i >= 0 and (pos < 0 or i < pos):
                    pos, flen = i, len(form)
            kind = "canary" if leak.canary else "leak"
            if pos >= 0:
                if ALLOW_MARK in _line_text(text, pos):
                    continue
                spans.append((pos, pos + flen))
                ln, col = line_col(text, pos)
            else:
                ln, col = 0, 0
            hits.append(Hit(label, ln, col, kind, leak.encoding, leak.label))
    for f in guard.scan_text(text, pii=pii):
        if any(f.start < e and s < f.end for s, e in spans):
            continue                      # the same secret, already reported by name
        if ALLOW_MARK in _line_text(text, f.start):
            continue
        value = text[f.start:f.end]
        if value.lstrip("\"'`").startswith(_PLACEHOLDER_PREFIXES):
            continue                      # an llmtap placeholder is meant to be committed
        if any(x in value for x in _DOC_EXAMPLES):
            continue                      # documentation examples ("sk-ant-...", AWS's published example keys)
        ln, col = line_col(text, f.start)
        hits.append(Hit(label, ln, col, f.kind, f.preview))
        spans.append((f.start, f.end))
    # pattern secrets hidden in an encoding (a base64'd .env, a hex-encoded key, a URL-encoded token)
    for pos, enc, decoded in _decoded_runs(text):
        if any(s <= pos < e for s, e in spans) or ALLOW_MARK in _line_text(text, pos):
            continue
        for f in guard.scan_text(decoded, pii=pii):
            value = decoded[f.start:f.end]
            if value.lstrip("\"'`").startswith(_PLACEHOLDER_PREFIXES) or any(x in value for x in _DOC_EXAMPLES):
                continue
            ln, col = line_col(text, pos)
            if (ln, col, f.kind) in {(h.line, h.col, h.kind) for h in hits}:
                continue
            hits.append(Hit(label, ln, col, f.kind, f"{f.preview}, {enc}-encoded"))
    hits.sort(key=lambda h: (h.line, h.col))
    return hits


def _excluded(display: str, patterns: Iterable[str]) -> bool:
    name = display.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(display, p) or fnmatch.fnmatch(name, p) for p in patterns)


def scan_paths(paths: Iterable[str], *, tripwire: Tripwire | None = None, pii: bool = False,
               all_files: bool = False, exclude: Iterable[str] = (), max_size: int = MAX_SIZE,
               read_stdin: Callable[[], bytes] | None = None) -> Result:
    """Scan files, folders, and ``-`` (stdin). Folders are listed with :func:`list_dir`."""
    res = Result()
    exclude = list(exclude)
    sources = {p.resolve() for p in (tripwire.env_files if tripwire is not None else [])}
    if tripwire is not None:
        res.own_secrets = tripwire.count()

    def one(display: str, raw: bytes) -> None:
        if len(raw) > max_size or is_binary(raw):
            res.skipped += 1
            return
        res.files += 1
        res.hits.extend(scan_text(_decode(raw), display, tripwire, pii))

    for arg in paths:
        if arg == "-":
            one("<stdin>", read_stdin() if read_stdin is not None else b"")
            continue
        p = Path(arg)
        if p.is_dir():
            rels, tracked = list_dir(p, all_files)
            for rel in rels:
                display = rel if arg in (".", "./") else (p / rel).as_posix()
                full = p / rel
                if full.resolve() in sources:     # the .env the secrets come from: of course it contains them
                    res.skipped += 1
                    if rel in tracked:
                        res.hits.append(Hit(display, 0, 0, "env_file", "", "tracked by git"))
                    continue
                if _excluded(display, exclude):
                    res.skipped += 1
                    continue
                try:
                    if full.is_symlink() or not full.is_file():
                        continue
                    if full.stat().st_size > max_size:
                        res.skipped += 1
                        continue
                    raw = full.read_bytes()
                except OSError as e:
                    res.errors.append(f"{display}: {e.strerror or e}")
                    continue
                one(display, raw)
            continue
        try:
            raw = p.read_bytes()
        except OSError as e:
            res.errors.append(f"{arg}: {e.strerror or e}")
            continue
        if p.resolve() in sources:
            # named on purpose (a pre-commit hook passes the files being committed): the .env itself is the leak
            res.skipped += 1
            res.hits.append(Hit(arg, 0, 0, "env_file", "", "holds your secrets"))
            continue
        one(arg, raw)
    return res


# ------------------------------------------------------------------------------------------------ annotations

def _gh_escape(s: str, prop: bool = False) -> str:
    s = s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    if prop:
        s = s.replace(":", "%3A").replace(",", "%2C")
    return s


def github_annotation(h: Hit, desc: str = "") -> str:
    """A ``::error`` workflow command, so the hit shows on the right line in the pull request."""
    props = [f"file={_gh_escape(h.file, True)}"]
    if h.line:
        props += [f"line={h.line}", f"col={h.col}"]
    props.append("title=llmtap scan")
    what = f"{h.kind}: {h.source} ({h.preview})" if h.source and h.preview else (
        f"{h.kind}: {h.source or h.preview}")
    if desc:
        what += f" - {desc}"
    return f"::error {','.join(props)}::{_gh_escape(what)}"
