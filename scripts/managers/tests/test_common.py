import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import common  # noqa: E402
import run  # noqa: E402


def test_tag_prints_one_line(capsys):
    common.tag("OK", "did a thing")
    assert capsys.readouterr().out == "  [OK] did a thing\n"


def test_backup_moves_to_bak_timestamp(tmp_path, capsys):
    f = tmp_path / "a.txt"
    f.write_text("x")
    dest = common.backup(f, now=time.localtime(0))
    assert not f.exists()
    assert os.path.basename(dest).startswith("a.txt.bak.")
    assert open(dest).read() == "x"
    assert "[BACKUP]" in capsys.readouterr().out


def test_backup_dry_run_changes_nothing(tmp_path, capsys):
    f = tmp_path / "a.txt"
    f.write_text("x")
    common.backup(f, dry_run=True)
    assert f.exists()
    assert "[WOULD BACKUP]" in capsys.readouterr().out


def test_backup_missing_path_returns_none(tmp_path):
    assert common.backup(tmp_path / "nope") is None


def test_backup_never_overwrites_a_backup(tmp_path):
    f = tmp_path / "a.txt"
    stamp = time.localtime(0)
    f.write_text("1")
    first = common.backup(f, now=stamp)
    f.write_text("2")
    second = common.backup(f, now=stamp)
    assert first != second
    assert open(first).read() == "1" and open(second).read() == "2"


def test_require_env_returns_value(monkeypatch):
    monkeypatch.setenv("DEV_DIR", "/dev/x")
    assert common.require_env("DEV_DIR") == "/dev/x"


def test_require_env_refuses_with_hint(monkeypatch, capsys):
    monkeypatch.delenv("DEV_DIR", raising=False)
    with pytest.raises(SystemExit) as e:
        common.require_env("DEV_DIR")
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert "DEV_DIR is not set" in err and "machine set" in err


def test_windows_only_refuses_elsewhere(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(SystemExit) as e:
        common.windows_only("x")
    assert e.value.code == 2
    monkeypatch.setattr(sys, "platform", "win32")
    common.windows_only("x")


def test_run_captures_and_dry_runs(capsys):
    r = common.run([sys.executable, "-c", "print('hi')"], capture=True)
    assert r.returncode == 0 and r.stdout.strip() == "hi"
    r = common.run(["definitely-not-run"], dry_run=True)
    assert r.returncode == 0
    assert "[WOULD RUN]" in capsys.readouterr().out


@pytest.mark.parametrize("name", run.MANAGERS)
def test_every_stub_answers_help(name, capsys):
    # argparse managers exit through SystemExit; ocr returns after its scripts' help.
    try:
        code = run.main([name, "--help"])
    except SystemExit as e:
        code = e.code
    assert code == 0
    assert f"usage: {name}" in capsys.readouterr().out


def test_unknown_manager(capsys):
    assert run.main(["nope"]) == 2
