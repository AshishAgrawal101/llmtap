"""`llmtap scan` on files and folders: patterns plus your own secrets in any encoding, for CI and pre-commit."""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from llmtap import cli, scanfiles

SECRET = "q8Xv2LmN4pR7tY1wZ3kBc6"                 # made up, shaped like a real token
AWS = "AKIA" + "Z7Q2MV4XN8RT3KLP"                  # made up, not AWS's documentation example
ANTHROPIC = "sk-ant-api03-" + "A1b2C3d4E5f6G7h8I9j0" * 4 + "-xyzAA"


def _tw(env_file: Path | None = None, environ: dict[str, str] | None = None) -> scanfiles.Tripwire:
    return scanfiles.make_tripwire([env_file] if env_file else [], use_env=environ is not None,
                                   environ=environ or {})


def test_folder_walk_finds_keys_and_skips_dependencies(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "settings.py").write_text(f'AWS_KEY = "{AWS}"\n')
    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "node_modules" / "pkg" / "index.js").write_text(f'const k = "{AWS}"\n')
    venv = tmp_path / "myenv312"
    (venv / "lib").mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text("home = /usr/bin\n")
    (venv / "lib" / "x.py").write_text(f'k = "{AWS}"\n')
    (tmp_path / "blob.bin").write_bytes(b"\0\1\2" + AWS.encode())
    res = scanfiles.scan_paths([str(tmp_path)])
    assert [(Path(h.file).name, h.line, h.kind) for h in res.hits] == [("settings.py", 1, "aws_access_key")]
    assert res.skipped == 1                       # the binary file
    assert AWS not in json.dumps([h.to_dict() for h in res.hits])


def test_own_secret_found_in_base64_and_never_printed(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(f"PAYMENTS_TOKEN={SECRET}\n")
    rec = tmp_path / "data"
    rec.mkdir()
    (rec / "call.json").write_text(json.dumps({"x": base64.b64encode(SECRET.encode()).decode()}))
    res = scanfiles.scan_paths([str(rec)], tripwire=_tw(env))
    assert res.own_secrets == 1
    [h] = res.hits
    assert h.kind == "leak" and h.source == "PAYMENTS_TOKEN from .env" and h.preview == "base64"
    assert h.line == 1 and SECRET not in json.dumps(h.to_dict())


def test_ci_secret_from_the_environment(tmp_path: Path) -> None:
    f = tmp_path / "fixture.txt"
    f.write_text(f"hello\nthe value is {SECRET} ok\n")
    res = scanfiles.scan_paths([str(f)], tripwire=_tw(environ={"DEPLOY_TOKEN": SECRET, "HOME": "/home/x"}))
    [h] = res.hits
    assert (h.kind, h.source, h.line, h.col) == ("leak", "DEPLOY_TOKEN from the environment", 2, 14)


def test_env_var_secrets_ignores_placeholders_and_non_secrets() -> None:
    got = scanfiles.env_var_secrets({"OPENAI_API_KEY": "llmtap-key-openai", "PATH": "/usr/bin:/bin",
                                     "GITHUB_TOKEN": "ghp_" + "a1B2" * 9})
    assert [label for label, _ in got] == ["GITHUB_TOKEN from the environment"]


def test_own_secret_reported_once_not_twice(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(f"ANTHROPIC_API_KEY={ANTHROPIC}\n")
    f = tmp_path / "app.py"
    f.write_text(f'client = Anthropic(api_key="{ANTHROPIC}")\n')
    res = scanfiles.scan_paths([str(f)], tripwire=_tw(env))
    assert [(h.kind, h.source) for h in res.hits] == [("leak", "ANTHROPIC_API_KEY from .env")]


def test_allow_mark_placeholders_and_doc_examples(tmp_path: Path) -> None:
    f = tmp_path / "README.md"
    f.write_text(f'key = "{AWS}"  # llmtap:allow (rotated test fixture)\n'
                 'aws = "AKIAIOSFODNN7EXAMPLE"\n'
                 'export ANTHROPIC_API_KEY=sk-ant-...\n'
                 'api_key = "llmtap-key-openai"\n')
    assert scanfiles.scan_paths([str(f)]).hits == []


def test_exclude_glob(tmp_path: Path) -> None:
    (tmp_path / "tests" / "fixtures").mkdir(parents=True)
    (tmp_path / "tests" / "fixtures" / "keys.py").write_text(f'k = "{AWS}"\n')
    assert scanfiles.scan_paths([str(tmp_path)], exclude=["*/tests/fixtures/*"]).hits == []
    assert len(scanfiles.scan_paths([str(tmp_path)]).hits) == 1


def test_naming_the_env_file_itself_is_a_finding(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(f"PAYMENTS_TOKEN={SECRET}\n")
    res = scanfiles.scan_paths([str(env)], tripwire=_tw(env))
    assert [(h.kind, h.source) for h in res.hits] == [("env_file", "holds your secrets")]
    # but scanning the folder skips the file the secrets come from (it's not in git)
    assert scanfiles.scan_paths([str(tmp_path)], tripwire=_tw(env)).hits == []


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_git_repo_tracked_env_and_ignored_files(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    env = tmp_path / ".env"
    env.write_text(f"PAYMENTS_TOKEN={SECRET}\n")
    (tmp_path / ".gitignore").write_text("build/\n")
    (tmp_path / "build").mkdir()
    (tmp_path / "build" / "out.js").write_text(f'k = "{AWS}"\n')          # ignored: skipped
    (tmp_path / "notes.txt").write_text(f"token {SECRET}\n")                # untracked, not ignored: scanned
    subprocess.run(["git", "-C", str(tmp_path), "add", ".env"], check=True)
    res = scanfiles.scan_paths([str(tmp_path)], tripwire=_tw(env))
    got = sorted((Path(h.file).name, h.kind) for h in res.hits)
    assert got == [(".env", "env_file"), ("notes.txt", "leak")]
    every = scanfiles.scan_paths([str(tmp_path)], tripwire=_tw(env), all_files=True)
    assert any(Path(h.file).name == "out.js" for h in every.hits)


def test_github_annotation_escapes_and_never_holds_the_value() -> None:
    h = scanfiles.Hit("dir,a/b:c.py", 3, 5, "leak", "base64", "TOKEN from .env")
    line = scanfiles.github_annotation(h, "100% bad\nreally")
    assert line == ("::error file=dir%2Ca/b%3Ac.py,line=3,col=5,title=llmtap scan::"
                    "leak: TOKEN from .env (base64) - 100%25 bad%0Areally")


# ---------------------------------------------------------------------------------------------------- CLI

def test_cli_scan_folder_with_own_secret(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    env = tmp_path / "secrets.env"
    env.write_text(f"PAYMENTS_TOKEN={SECRET}\n")
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.py").write_text(f"x = '{SECRET}'\n")
    (src / "b.py").write_text("print('hi')\n")
    assert cli.main(["scan", str(src), "--env-file", str(env), "--no-env"]) == 1
    out = capsys.readouterr().out
    assert "PAYMENTS_TOKEN from secrets.env" in out and "in 2 files" in out and SECRET not in out
    assert cli.main(["scan", str(src), "--env-file", str(env), "--no-env", "--exclude", "a.py"]) == 0
    out = capsys.readouterr().out
    assert "no secrets found in 1 file" in out and "1 of your own secret" in out


def test_cli_scan_github_annotations(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    (tmp_path / "k.py").write_text(f'aws = "{AWS}"\n')
    assert cli.main(["scan", str(tmp_path), "--no-env"]) == 1
    out = capsys.readouterr().out
    assert "::error file=" in out and "line=1" in out and "aws_access_key" in out and AWS not in out


def test_cli_scan_json_and_no_own_secrets(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    env = tmp_path / ".env"
    env.write_text(f"PAYMENTS_TOKEN={SECRET}\n")
    f = tmp_path / "a.txt"
    f.write_text(SECRET + "\n")
    assert cli.main(["scan", str(f), "--env-file", str(env), "--no-env", "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data == [{"file": str(f), "line": 1, "col": 1, "kind": "leak", "preview": "plain",
                     "source": "PAYMENTS_TOKEN from .env"}]
    assert cli.main(["scan", str(f), "--env-file", str(env), "--no-own-secrets"]) == 0


def test_cli_scan_missing_path_is_an_error(tmp_path: Path) -> None:
    assert cli.main(["scan", str(tmp_path / "nope")]) == 2


def test_action_and_hook_files_exist() -> None:
    root = Path(__file__).resolve().parents[1]
    action = (root / "scan" / "action.yml").read_text(encoding="utf-8")
    assert "llmtap-proxy==$want" in action and "-m llmtap scan" in action
    hook = (root / ".pre-commit-hooks.yaml").read_text(encoding="utf-8")
    assert "id: llmtap-scan" in hook and "entry: llmtap scan" in hook
