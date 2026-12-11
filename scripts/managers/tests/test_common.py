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


# ---- Pretty output / Plain output ------------------------------------------
def test_plain_table_is_tab_joined_without_header():
    rows = [["a", "/x", ""], ["bb", "/yy", "p,q", ("(missing)", "red")]]
    assert common.table(rows, ("NAME", "PATH"), pretty=False) == ["a\t/x\t", "bb\t/yy\tp,q\t(missing)"]


def test_pretty_table_aligns_columns_without_trailing_spaces():
    rows = [["a", "/x", ""], ["bb", "/yy", "p"]]
    out = common.table(rows, ("NAME", "PATH", "ALIASES"), pretty=True, colored=False)
    assert out == ["NAME  PATH  ALIASES", "a     /x", "bb    /yy   p"]


def test_pretty_table_colors_header_and_cells():
    out = common.table([["a", ("(missing)", "red")]], ("N", "S"), pretty=True, colored=True)
    assert out[0] == "\033[1mN\033[0m  \033[1mS\033[0m"
    assert out[1] == "a  \033[31m(missing)\033[0m"


def test_fields_pads_labels():
    assert common.fields([("name", "x"), ("aliases", "-")], colored=False) == ["name:    x", "aliases: -"]


def test_plain_action_matches_fixed_width_text():
    assert common.action("add", "x") == "add      x"
    assert common.action("unalias", "a") == "unalias  a"
    assert common.action("would:", "push") == "would: push"
    assert common.action("ok") == "ok"


def test_pretty_action_has_symbol_and_same_padding():
    assert common.action("add", "x", pretty=True, colored=False, encoding="utf-8") == "+ add      x"
    assert common.action("remove", "x", pretty=True, colored=False, encoding="utf-8") == "\u2212 remove   x"
    assert common.action("ok", "x", pretty=True, colored=True, encoding="utf-8") == \
        "\033[2m\u2713\033[0m \033[2mok\033[0m       x"


def test_pretty_action_falls_back_to_ascii():
    assert common.action("ok", "x", pretty=True, colored=False, encoding="cp1252") == "v ok       x"
    assert common.action("remove", "x", pretty=True, colored=False, encoding="ascii") == "- remove   x"


def test_no_color_drops_colors(monkeypatch):
    monkeypatch.setenv("NO_COLOR", "1")
    assert common.paint("x", "red") == "x"
    assert common.action("add", "x", pretty=True, encoding="utf-8") == "+ add      x"


def test_is_pretty_tty_hook_and_plain_flag(monkeypatch):
    class Pipe:
        def isatty(self):
            return False

    monkeypatch.delenv("MANAGER_ASSUME_TTY", raising=False)
    assert common.is_pretty(stream=Pipe()) is False
    monkeypatch.setenv("MANAGER_ASSUME_TTY", "1")
    assert common.is_pretty(stream=Pipe()) is True
    assert common.is_pretty(plain=True, stream=Pipe()) is False
