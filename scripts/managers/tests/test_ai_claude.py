"""Tests for scripts/managers/ai/claude.py and codex.py (pure parts): the sync-settings merge logic,
the Windows-only hook filter, the CLAUDE.md active-line scan, the sh.exe PATH stand-in and the
Codex marker migration. The black-box tests through bin/ai are in tests/managers/ai-claude-*.test.js
and ai-codex-setup.test.js. Nothing here runs a CLI or touches ~."""
import copy
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ai import claude, codex  # noqa: E402


def apply_all(common, local):
    items = claude.diff_settings(common, local)
    for i in items:
        i["apply"]()
    return items


def test_in_sync_has_no_items():
    s = {"model": "opus", "permissions": {"allow": ["Read", "Bash"]}, "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "x"}]}]}}
    assert claude.diff_settings(s, copy.deepcopy(s)) == []


def test_missing_keys_and_list_elements_are_adds_and_applied():
    common = {"model": "opus", "permissions": {"allow": ["Read", "Bash"], "deny": ["rm"]}}
    local = {"permissions": {"allow": ["Bash"]}, "mine": 1}
    items = apply_all(common, local)
    assert [(i["kind"], i["path"]) for i in items] == [
        ("add", "model"), ("add", 'permissions.allow += "Read"'), ("add", "permissions.deny")]
    assert local == {"permissions": {"allow": ["Bash", "Read"], "deny": ["rm"]}, "mine": 1, "model": "opus"}


def test_scalar_and_type_mismatch_are_conflicts():
    common = {"model": "opus", "env": {"A": "1"}, "list": [1]}
    local = {"model": "sonnet", "env": "flat", "list": {"x": 1}}
    items = claude.diff_settings(common, local)
    assert [(i["kind"], i["path"]) for i in items] == [("conflict", "model"), ("conflict", "env"), ("conflict", "list")]
    assert items[0]["local"] == "sonnet" and items[0]["common"] == "opus"
    for i in items:
        i["apply"]()
    assert local == common


def test_objects_in_lists_match_by_deep_equality_ignoring_key_order():
    common = {"mcp": [{"a": 1, "b": 2}]}
    assert claude.diff_settings(common, {"mcp": [{"b": 2, "a": 1}]}) == []
    assert claude.diff_settings({"n": 1}, {"n": 1.0}) == []


def test_hooks_identified_by_matcher_type_and_command():
    hook = {"type": "command", "command": "run.sh", "timeout": 5}
    common = {"hooks": {"SessionStart": [{"matcher": "startup", "hooks": [hook]}],
                        "Stop": [{"hooks": [{"type": "command", "command": "stop.sh"}]}]}}
    local = {"hooks": {"SessionStart": [{"matcher": "startup", "hooks": [{"type": "command", "command": "run.sh"}]},
                                        {"matcher": "resume", "hooks": []}],
                       "Stop": [{"matcher": "x", "hooks": [{"type": "command", "command": "stop.sh"}]}]}}
    items = apply_all(common, local)
    # Same (matcher, type, command) counts as present even with other fields; another matcher does not.
    assert [i["path"] for i in items] == ["hooks.Stop[no matcher] -> stop.sh"]
    assert local["hooks"]["Stop"][-1] == {"hooks": [{"type": "command", "command": "stop.sh"}]}


def test_hook_added_to_the_existing_group_of_its_matcher():
    common = {"hooks": {"SessionStart": [{"matcher": "startup", "hooks": [{"type": "command", "command": "b"}]}]}}
    local = {"hooks": {"SessionStart": [{"matcher": "startup", "hooks": [{"type": "command", "command": "a"}]}]}}
    items = apply_all(common, local)
    assert items[0]["path"] == "hooks.SessionStart[matcher 'startup'] -> b"
    assert [h["command"] for h in local["hooks"]["SessionStart"][0]["hooks"]] == ["a", "b"]


def test_strip_windows_only_hooks():
    common = {"hooks": {
        "SessionStart": [{"matcher": "startup", "hooks": [
            {"type": "command", "command": "~/x.sh"},
            {"type": "command", "command": 'powershell.exe -File "a.ps1"'}]}],
        "Stop": [{"hooks": [{"type": "command", "command": "pwsh -NoProfile -File b.ps1"}]}]}}
    skipped = claude.strip_windows_only_hooks(common)
    assert skipped == ['hooks.SessionStart: powershell.exe -File "a.ps1"', "hooks.Stop: pwsh -NoProfile -File b.ps1"]
    assert common == {"hooks": {"SessionStart": [{"matcher": "startup", "hooks": [{"type": "command", "command": "~/x.sh"}]}]}}
    assert claude.strip_windows_only_hooks({"hooks": {"S": [{"hooks": [{"command": "mypwshtool run"}]}]}}) == []


def test_short_and_canon():
    assert claude.short("Read") == '"Read"'
    assert claude.short({"a": [1, 2]}) == '{"a":[1,2]}'
    assert len(claude.short("x" * 200)) == 110 and claude.short("x" * 200).endswith("...")
    assert claude.canon({"b": 1, "a": 2}) == claude.canon({"a": 2, "b": 1})


def test_strict_json_rejects_what_claude_code_rejects(tmp_path):
    for bad in ('{"a": 1,}', '{"a": NaN}', "{'a': 1}"):
        p = tmp_path / "s.json"
        p.write_text(bad, encoding="utf-8")
        try:
            claude.read_strict_json(str(p), "settings.json")
        except claude.SettingsError as e:
            assert "not strict JSON" in str(e)
        else:
            raise AssertionError(bad)
    p = tmp_path / "bom.json"
    p.write_bytes(b'\xef\xbb\xbf{"a": 1}')
    assert claude.read_strict_json(str(p), "x") == {"a": 1}


def test_active_lines_skip_fences_and_code_spans():
    text = "a `@x/COMMON_CLAUDE.md` b\n```\n@in/fence\n```\n~~~~\n```\nstill\n~~~~\n@~/dotfiles/claude/COMMON_CLAUDE.md\r\n"
    assert list(claude.active_lines(text)) == ["a  b", "@~/dotfiles/claude/COMMON_CLAUDE.md", ""]


def test_json_path_store_appends_to_user(tmp_path):
    f = tmp_path / "path.json"
    f.write_text(json.dumps({"Machine": "C:\\A;", "User": "C:\\B;"}), encoding="utf-8")
    store = claude.JsonPath(str(f))
    assert store.dirs() == ["C:\\A", "C:\\B"]
    store.append_user("C:\\Git\\bin")
    assert json.loads(f.read_text(encoding="utf-8"))["User"] == "C:\\B;C:\\Git\\bin"
    empty = claude.JsonPath(str(tmp_path / "none.json"))
    empty.append_user("D")
    assert empty.dirs() == ["D"]


def test_codex_old_markers_are_migrated():
    for old in codex.OLD_BEGINS:
        text, migrate = codex.Setup.normalize_markers(f"x\n{old}\nbody\n{codex.END}\n")
        assert migrate and text == f"x\n{codex.BEGIN}\nbody\n{codex.END}\n"
    assert codex.Setup.normalize_markers(codex.BEGIN) == (codex.BEGIN, False)
