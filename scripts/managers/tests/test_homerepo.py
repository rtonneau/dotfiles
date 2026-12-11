import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import homerepo  # noqa: E402


def _fake_link(monkeypatch, target, is_win):
    monkeypatch.setattr(homerepo, "IS_WIN", is_win)
    monkeypatch.setattr(homerepo.os.path, "islink", lambda p: True)
    monkeypatch.setattr(homerepo.os, "readlink", lambda p: target)


def test_link_target_drops_the_windows_long_path_prefix(monkeypatch):
    # A link made by mklink or New-Item reads back as \\?\C:\...
    _fake_link(monkeypatch, "\\\\?\\C:\\repo\\homerepo\\box-a\\AGENTS.md", True)
    assert homerepo._link_target("x") == os.path.normpath("C:\\repo\\homerepo\\box-a\\AGENTS.md")


def test_link_target_turns_a_unc_prefix_into_a_share_path(monkeypatch):
    _fake_link(monkeypatch, "\\\\?\\UNC\\server\\share\\AGENTS.md", True)
    assert homerepo._link_target("x") == os.path.normpath("\\\\server\\share\\AGENTS.md")


def test_link_target_keeps_a_posix_target(monkeypatch):
    _fake_link(monkeypatch, "/repo/homerepo/box-a/AGENTS.md", False)
    assert homerepo._link_target("x") == "/repo/homerepo/box-a/AGENTS.md"


def test_link_target_is_none_for_a_regular_file(tmp_path):
    f = tmp_path / "AGENTS.md"
    f.write_text("x")
    assert homerepo._link_target(str(f)) is None


def test_first_prose_joins_a_wrapped_paragraph_and_stops_at_a_block(tmp_path):
    f = tmp_path / "README.md"
    f.write_text("# T\n\nOne line,\n  two | lines.\n- list\n", encoding="utf-8")
    assert homerepo.first_prose(str(f)) == "One line, two  lines."


def test_overlay_dir_is_dotfiles_private_else_home_dotfiles_private(monkeypatch, tmp_path):
    monkeypatch.setenv("DOTFILES_PRIVATE", str(tmp_path / "ov"))
    assert homerepo.overlay_dir() == homerepo._real(str(tmp_path / "ov"))
    monkeypatch.delenv("DOTFILES_PRIVATE")
    monkeypatch.setenv("PROJ_HOME", str(tmp_path))
    assert homerepo.overlay_dir() == homerepo._real(str(tmp_path / "dotfiles-private"))


def test_store_path_is_in_the_overlay(monkeypatch, tmp_path):
    monkeypatch.setenv("DOTFILES_PRIVATE", str(tmp_path))
    assert homerepo.store_path("Box", "al") == os.path.join(homerepo._real(str(tmp_path)), "homerepo", "Box-al")


def test_require_overlay_names_the_path_and_how_to_create_it(monkeypatch, tmp_path):
    gone = tmp_path / "gone"
    monkeypatch.setenv("DOTFILES_PRIVATE", str(gone))
    try:
        homerepo.require_overlay()
    except homerepo.HomerepoError as e:
        msg = str(e)
    else:
        raise AssertionError("no error")
    assert str(gone) in msg and "git clone <url>" in msg and "git init" in msg
    gone.mkdir()
    assert homerepo.require_overlay() == homerepo._real(str(gone))


def test_glob_re_matches_like_the_overrides_file():
    assert homerepo._glob_re("**/*-build").match("a/b/x-build")
    assert homerepo._glob_re("**/*-build").match("x-build")
    assert not homerepo._glob_re("skip").match("skip/sub")


def test_alias_rows_reads_the_aliases_table_and_strips_backticks():
    lines = ["| Path | What it is | Instructions |", "| --- | --- | --- |", "| `~/a` | d | none |", "",
             "## Aliases", "", "| Alias | Project |", "| --- | --- |", "| gps | grill-plan-ship |",
             "| h | `~/extra` |", ""]
    assert homerepo.alias_rows(lines) == [("gps", "grill-plan-ship"), ("h", "~/extra")]
    assert homerepo.alias_rows(lines[:4]) == []


def test_skeleton_has_an_empty_aliases_table():
    lines = homerepo.skeleton("u", "h").splitlines()
    assert homerepo.table_index(lines, homerepo.ALIAS_HEADER) > homerepo.table_index(lines)
    assert homerepo.alias_rows(lines) == []


def _origin(monkeypatch, url, code=0):
    class R:
        returncode = code
        stdout = url + "\n"
    monkeypatch.setattr(homerepo.subprocess, "run", lambda *a, **k: R())


def test_github_url_normalizes_https_ssh_and_dot_git(monkeypatch):
    for remote in ("https://github.com/own/repo.git", "git@github.com:own/repo.git",
                   "ssh://git@github.com/own/repo", "https://tok@github.com/own/repo/"):
        _origin(monkeypatch, remote)
        assert homerepo.github_url("x") == "https://github.com/own/repo"


def test_github_url_is_empty_for_other_hosts_and_failures(monkeypatch):
    _origin(monkeypatch, "https://gitlab.com/own/repo.git")
    assert homerepo.github_url("x") == ""
    _origin(monkeypatch, "", code=2)
    assert homerepo.github_url("x") == ""


def test_with_github_sets_the_fourth_cell_and_keeps_the_others():
    assert homerepo.with_github("| `~/a` | d | none |", "U") == "| `~/a` | d | none | U |"
    assert homerepo.with_github("| `~/a` | d | none | old |", "") == "| `~/a` | d | none | |"
