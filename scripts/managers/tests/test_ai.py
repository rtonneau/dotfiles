"""Tests for scripts/managers/ai (pure parts): the Codex config.toml editing of ai mcp, its
per-OS launch specs and pins, and common.which. The black-box tests through bin/ai are in
tests/managers/ai-mcp.test.js and ai-plugins.test.js. Nothing here runs a CLI or touches ~."""
import argparse
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import common  # noqa: E402
from ai import mcp  # noqa: E402

UVX = {"name": "word", "kind": "uvx", "package": "word-mcp-live", "entry": "word_mcp_server"}
NPX = {"name": "n", "kind": "npx", "package": "@scope/pkg", "args": ["--stdio"]}


def manager(monkeypatch, tmp_path, servers=()):
    manifest = tmp_path / "m.json"
    manifest.write_text('{"servers": %s}' % __import__("json").dumps(list(servers)), encoding="utf-8")
    monkeypatch.setenv("MCP_MANAGE_MANIFEST", str(manifest))
    opt = argparse.Namespace(command="list", names=[], client="all", all=False, env={}, yes=True, dry_run=False)
    return mcp.Manager(opt)


def test_toml_strings_round_trip():
    for s in ["plain", 'with "quotes"', "C:\\Tools\\x.exe", "both \\ and '"]:
        assert mcp.from_toml_string(mcp.to_toml_string(s)) == s
    assert mcp.to_toml_string("C:\\x") == "'C:\\x'"
    assert mcp.from_toml_array('["a", \'b\', "c \\"d\\""]') == ["a", "b", 'c "d"']


@pytest.mark.parametrize("nl", ["\n", "\r\n"])
def test_set_and_remove_codex_server_keep_the_rest(nl):
    text = nl.join(['model = "x"', "", "[mcp_servers.word]", 'command = "old"', 'args = ["a"]', "enabled = true", "",
                    "[mcp_servers.word.tools.t]", 'approval_mode = "approve"', "", "[other]", "k = 1", ""])
    spec = {"command": "uvx", "args": ["--from", "word-mcp-live==1.0", "word_mcp_server"]}
    out = mcp.set_codex_server(text, dict(UVX, codex={"tool_timeout_sec": 120}), spec, {"B": "2", "A": "1"})
    want = nl.join(["[mcp_servers.word]", 'command = "uvx"', 'args = ["--from", "word-mcp-live==1.0", "word_mcp_server"]',
                    "enabled = true", "tool_timeout_sec = 120", "", "[mcp_servers.word.env]", 'A = "1"', 'B = "2"', ""])
    assert want in out
    assert "[mcp_servers.word.tools.t]" in out and "[other]" in out
    assert mcp.read_codex_servers(out)["word"] == {"command": "uvx", "args": spec["args"], "env": {"A": "1", "B": "2"}}
    gone = mcp.remove_codex_server(out, "word")
    assert "mcp_servers.word" not in gone and "[other]" in gone and 'model = "x"' in gone


def test_launch_spec_per_os(monkeypatch, tmp_path):
    m = manager(monkeypatch, tmp_path)
    monkeypatch.setattr(mcp, "IS_WIN", True)
    assert m.launch_spec(NPX, "1.2.3") == {"command": "cmd", "args": ["/c", "npx", "-y", "@scope/pkg@1.2.3", "--stdio"]}
    monkeypatch.setattr(mcp, "IS_WIN", False)
    assert m.launch_spec(NPX, "1.2.3") == {"command": "npx", "args": ["-y", "@scope/pkg@1.2.3", "--stdio"]}
    assert m.launch_spec(UVX, "1.0") == {"command": "uvx", "args": ["--from", "word-mcp-live==1.0", "word_mcp_server"]}


def test_pins_and_versions(monkeypatch, tmp_path):
    m = manager(monkeypatch, tmp_path)
    assert m.pin_of(NPX, {"args": ["/c", "npx", "-y", "@scope/pkg@1.2.3"]}) == "1.2.3"
    assert m.pin_of(UVX, {"args": ["--from", "word-mcp-live==1.6.0", "word_mcp_server"]}) == "1.6.0"
    assert m.pin_of(UVX, {"args": ["word-mcp-live@latest"]}) == "latest"
    assert m.cmp_ver("1.10.0", "1.9.9") > 0 and m.cmp_ver("2.0", "2.0.0") == 0 and m.cmp_ver("1.0rc1", "1.0.1") < 0


def test_which_finds_programs_the_os_can_run(tmp_path, monkeypatch):
    bare = tmp_path / "tool"
    bare.write_text("#!/bin/sh\n")
    bare.chmod(0o755)
    if os.name == "nt":
        monkeypatch.setenv("PATHEXT", ".COM;.EXE;.BAT;.CMD")
        assert common.which("tool", str(tmp_path)) is None, "a file without extension cannot run on Windows"
        (tmp_path / "tool.cmd").write_text("@echo off\r\n")
        assert common.which("tool", str(tmp_path)) == str(tmp_path / "tool.cmd")
        assert common.which(str(tmp_path / "tool")) == str(tmp_path / "tool.cmd")
    else:
        assert common.which("tool", str(tmp_path)) == str(bare)
        bare.chmod(0o644)
        assert common.which("tool", str(tmp_path)) is None, "not executable"
    assert common.which("no-such-tool", str(tmp_path)) is None


def test_program_argv_posix_is_unchanged(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("POSIX branch")
    tool = tmp_path / "tool"
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert common.program_argv("tool", ['a"%&']) == [str(tool), 'a"%&']


@pytest.mark.skipif(os.name != "nt", reason="Windows .cmd shims")
def test_program_argv_unwraps_npm_shims_and_refuses_other_cmd(tmp_path, monkeypatch):
    node = sys.executable  # any existing .exe stands in for node.exe
    mod = tmp_path / "node_modules" / "pkg"
    mod.mkdir(parents=True)
    (mod / "cli.js").write_text("")
    (mod / "tool.exe").write_text("")
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("PATHEXT", ".COM;.EXE;.BAT;.CMD")
    # Old cmd-shim: node.exe next to it, else `node` (not on PATH here: falls to node.exe below).
    (tmp_path / "old.cmd").write_text("\r\n".join([
        r'@IF EXIST "%~dp0\node.exe" (', r'  "%~dp0\node.exe"  "%~dp0\node_modules\pkg\cli.js" %*', ") ELSE (",
        r'  node  "%~dp0\node_modules\pkg\cli.js" %*', ")", ""]))
    assert common.shim_argv(str(tmp_path / "old.cmd")) is None, "no node.exe beside it and no node on PATH"
    (tmp_path / "node.exe").write_bytes(open(node, "rb").read(16))
    assert common.program_argv("old", ['%PATH%"']) == [str(tmp_path / "node.exe"), str(mod / "cli.js"), '%PATH%"']
    # A shim around an .exe (the claude layout).
    (tmp_path / "wrap.cmd").write_text("\r\n".join(
        ["@ECHO off", "SET dp0=%~dp0", r'"%dp0%\node_modules\pkg\tool.exe"   %*', ""]))
    assert common.program_argv("wrap", ["x"]) == [str(mod / "tool.exe"), "x"]
    # An .exe anywhere on PATH wins over a .cmd earlier on PATH.
    other = tmp_path / "other"
    other.mkdir()
    (other / "wrap.exe").write_text("")
    monkeypatch.setenv("PATH", os.pathsep.join([str(tmp_path), str(other)]))
    assert common.program_argv("wrap", ["x"]) == [str(other / "wrap.exe"), "x"]
    # Any other .cmd: refused when an argument holds a metacharacter; the value is never shown.
    (tmp_path / "plain.cmd").write_text("@echo off\r\ncall :run %*\r\n")
    assert common.program_argv("plain", ["safe"]) == [str(tmp_path / "plain.cmd"), "safe"]
    with pytest.raises(common.CommandRefused) as e:
        common.program_argv("plain", ['s3cr3t"&x'])
    assert "cmd.exe would reinterpret" in str(e.value) and "s3cr3t" not in str(e.value)
