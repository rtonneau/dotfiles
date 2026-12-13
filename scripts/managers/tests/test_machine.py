"""Tests for scripts/managers/machine.py: machine set (both OS branches, through the
User-env seam and a stubbed check-env), pwsh-profile on a temp profile, and the conda
draft/restore logic with conda faked. Nothing here touches the real registry, ~/.config,
$PROFILE or conda."""
import argparse
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import machine  # noqa: E402


@pytest.fixture(autouse=True)
def _no_real_side_effects(monkeypatch):
    """Every test: no prompt, a stubbed check-env that records what it sees."""
    seen = []

    def fake_check(extra, unset=()):
        seen.append((dict(extra), tuple(unset)))
        return 0

    monkeypatch.setattr(machine, "_can_prompt", lambda: False)
    monkeypatch.setattr(machine, "_run_check_env", fake_check)
    for n in machine.USER_VARS:
        monkeypatch.delenv(n, raising=False)
    return seen


def ns(**kw):
    base = dict(dev_dir=None, g4_root=None, studies_root=None, dry_run=False)
    base.update(kw)
    return argparse.Namespace(**base)


# ============================================================================ set (Windows branch)

@pytest.fixture
def store(tmp_path, monkeypatch):
    path = tmp_path / "user-env.json"
    monkeypatch.setenv("MACHINE_USER_ENV", str(path))
    return path


def read_store(path):
    return json.loads(path.read_text()) if path.exists() else {}


def test_user_env_uses_the_json_seam(store):
    env = machine.user_env()
    assert isinstance(env, machine.JsonUserEnv)
    env.set("DEV_DIR", "x")
    assert env.get("DEV_DIR") == "x" and env.get("G4_ROOT") is None


def test_set_windows_sets_all_three(tmp_path, store, capsys, _no_real_side_effects):
    dev, g4 = tmp_path / "dev", tmp_path / "g4"
    dev.mkdir(), g4.mkdir()
    studies = tmp_path / "studies"
    code = machine.set_windows(ns(dev_dir=str(dev) + os.sep, g4_root=str(g4), studies_root=str(studies)))
    out = capsys.readouterr().out
    assert code == 0, out
    assert read_store(store) == {"DEV_DIR": str(dev), "G4_ROOT": str(g4), "STUDIES_ROOT": str(studies)}
    assert studies.is_dir()
    assert "[OK] DEV_DIR set:" in out and "[NOTE]" in out
    assert _no_real_side_effects[-1][0]["G4_ROOT"] == str(g4)
    assert os.environ["DEV_DIR"] == str(dev)


def test_set_windows_dry_run_changes_nothing(tmp_path, store, capsys):
    dev = tmp_path / "dev"
    dev.mkdir()
    studies = tmp_path / "studies"
    code = machine.set_windows(ns(dev_dir=str(dev), g4_root=str(dev), studies_root=str(studies), dry_run=True))
    out = capsys.readouterr().out
    assert code == 0, out
    assert "would: set DEV_DIR=" in out and "would: create" in out
    assert not store.exists() and not studies.exists()


def test_set_windows_missing_values_fail_without_terminal(store, capsys):
    assert machine.set_windows(ns()) == 1
    out = capsys.readouterr().out
    assert "pass --dev-dir <path>" in out and "pass --g4-root <path>" in out
    assert "[SKIP] STUDIES_ROOT is not set" in out


def test_set_windows_prompt_uses_the_default(tmp_path, store, capsys, monkeypatch):
    dev = tmp_path / "dev"
    g4 = dev / "GEANT4" / "geant4-v11.0.0-install"
    g4.mkdir(parents=True)
    store.write_text(json.dumps({"DEV_DIR": str(dev)}))
    monkeypatch.setattr(machine, "_can_prompt", lambda: True)
    monkeypatch.setattr(machine, "_ask", lambda prompt: "")
    assert machine.set_windows(ns()) == 0
    assert read_store(store)["G4_ROOT"] == str(g4)
    assert "STUDIES_ROOT: skipped (optional)" in capsys.readouterr().out


def test_default_g4_root_needs_exactly_one_install(tmp_path):
    (tmp_path / "GEANT4" / "geant4-v1-install").mkdir(parents=True)
    assert machine.default_g4_root(str(tmp_path)).endswith("geant4-v1-install")
    (tmp_path / "GEANT4" / "geant4-v2-install").mkdir()
    assert machine.default_g4_root(str(tmp_path)) is None
    assert machine.default_g4_root(None) is None


def test_set_windows_fails_when_check_env_fails(tmp_path, store, monkeypatch):
    monkeypatch.setattr(machine, "_run_check_env", lambda extra, unset=(): 1)
    store.write_text(json.dumps({"DEV_DIR": str(tmp_path), "G4_ROOT": str(tmp_path)}))
    assert machine.set_windows(ns()) == 1


# ============================================================================ set (Linux branch)

@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("USERPROFILE", str(h))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(h / ".config"))

    def parse(path):  # what sourcing the file gives, for the files machine writes
        if not os.path.isfile(path):
            return ""
        for line in open(path, encoding="utf-8"):
            if line.startswith("export DEV_DIR="):
                v = line[len("export DEV_DIR="):].rstrip("\n")
                return v[1:-1].replace("'\\''", "'")
        return ""

    monkeypatch.setattr(machine, "file_value", parse)
    return h


def env_file(home):
    return home / ".config" / "dotfiles" / "dev-env.sh"


def test_shell_quote_escapes_single_quotes():
    assert machine.shell_quote("it's") == "'it'\\''s'"


def test_normalize_posix_dir_expands_tilde_and_strips(home):
    assert machine.normalize_posix_dir('  "~/DEV/"  ') == os.path.normpath(os.path.join(str(home), "DEV"))


def test_set_posix_writes_then_skips_then_backs_up(tmp_path, home, capsys):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    assert machine.set_posix(ns(dev_dir=str(a))) == 0
    assert machine.file_value(str(env_file(home))) == str(a)
    assert machine.set_posix(ns(dev_dir=str(a))) == 0
    assert "[SKIP] DEV_DIR already set to" in capsys.readouterr().out
    assert machine.set_posix(ns(dev_dir=str(b))) == 0
    out = capsys.readouterr().out
    assert "[BACKUP]" in out and "DEV_DIR changed:" in out
    names = os.listdir(env_file(home).parent)
    assert any(n.startswith("dev-env.sh.bak.") for n in names)
    assert machine.file_value(str(env_file(home))) == str(b)


def test_set_posix_dry_run_and_missing_dir(tmp_path, home, capsys):
    assert machine.set_posix(ns(dev_dir=str(tmp_path), dry_run=True)) == 0
    assert "would: write DEV_DIR=" in capsys.readouterr().out
    assert not env_file(home).exists()
    assert machine.set_posix(ns(dev_dir=str(tmp_path / "missing"))) == 1
    assert "is not an existing directory - nothing changed" in capsys.readouterr().out


def test_set_posix_environment_value_and_no_terminal(tmp_path, home, capsys, monkeypatch, _no_real_side_effects):
    assert machine.set_posix(ns()) == 1
    assert "pass --dev-dir <path>" in capsys.readouterr().out
    assert _no_real_side_effects[-1][1] == ("DEV_DIR",)
    monkeypatch.setenv("DEV_DIR", str(tmp_path))
    assert machine.set_posix(ns()) == 0
    assert "(from the environment)" in capsys.readouterr().out


def test_set_posix_refuses_windows_only_options(home):
    assert machine.set_posix(ns(g4_root="/x")) == 2


# ============================================================================ pwsh-profile

@pytest.fixture
def repo(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    (r / "shell").mkdir(parents=True)
    (r / "shell" / "Microsoft.PowerShell_profile.ps1").write_bytes(b"line1\r\nline2\r\n")
    monkeypatch.setattr(machine, "REPO_DIR", str(r))
    return r


def prof_args(target, **kw):
    return argparse.Namespace(target=str(target), update=kw.get("update", False), dry_run=kw.get("dry_run", False))


BLOCK = f"{machine.BLOCK_BEGIN}\nline1\nline2\n{machine.BLOCK_END}"


def test_profile_created_when_missing(tmp_path, repo):
    target = tmp_path / "p" / "profile.ps1"
    assert machine.cmd_pwsh_profile(prof_args(target)) == 0
    assert target.read_text() == BLOCK + "\n"


def test_profile_dry_run_creates_nothing(tmp_path, repo, capsys):
    target = tmp_path / "profile.ps1"
    assert machine.cmd_pwsh_profile(prof_args(target, dry_run=True)) == 0
    assert not target.exists() and "would: create" in capsys.readouterr().out


def test_profile_block_appended_with_backup(tmp_path, repo, capsys):
    target = tmp_path / "profile.ps1"
    target.write_text("mine\n")
    assert machine.cmd_pwsh_profile(prof_args(target)) == 0
    assert target.read_text() == "mine\n\n" + BLOCK + "\n"
    baks = [n for n in os.listdir(tmp_path) if n.startswith("profile.ps1.bak.")]
    assert len(baks) == 1 and (tmp_path / baks[0]).read_text() == "mine\n"
    assert machine.cmd_pwsh_profile(prof_args(target)) == 0
    assert "identical" in capsys.readouterr().out


def test_profile_identical_without_marker_is_skipped(tmp_path, repo, capsys):
    target = tmp_path / "profile.ps1"
    target.write_text("line1\nline2\n")
    assert machine.cmd_pwsh_profile(prof_args(target)) == 0
    assert "[SKIP]" in capsys.readouterr().out
    assert target.read_text() == "line1\nline2\n"


def test_profile_outdated_block_needs_update(tmp_path, repo, capsys):
    target = tmp_path / "profile.ps1"
    old = f"before\n{machine.BLOCK_BEGIN}\nline1\nold\n{machine.BLOCK_END}\nafter\n"
    target.write_text(old)
    assert machine.cmd_pwsh_profile(prof_args(target)) == 1
    out = capsys.readouterr().out
    assert "[DIFF]" in out and "  - old" in out and "  + line2" in out and "--update" in out
    assert target.read_text() == old
    assert machine.cmd_pwsh_profile(prof_args(target, update=True, dry_run=True)) == 0
    assert target.read_text() == old
    assert machine.cmd_pwsh_profile(prof_args(target, update=True)) == 0
    assert target.read_text() == f"before\n{BLOCK}\nafter\n"


def test_profile_missing_source_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(machine, "REPO_DIR", str(tmp_path))
    assert machine.cmd_pwsh_profile(prof_args(tmp_path / "p.ps1")) == 1


# ============================================================================ conda: fake

class FakeConda:
    """Answers machine._conda from a table; records every call."""

    def __init__(self, answers=None, fail=()):
        self.answers = answers or {}
        self.fail = list(fail)
        self.calls = []

    def __call__(self, args, capture=True, merge=False):
        key = " ".join(args)
        self.calls.append(key)
        for prefix in self.fail:
            if key.startswith(prefix):
                return 1, ""
        out = self.answers.get(key, "")
        if callable(out):
            out = out()
        return 0, out if isinstance(out, str) else json.dumps(out)


@pytest.fixture
def on_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(machine, "conda_available", lambda: True)


def install(monkeypatch, fake):
    monkeypatch.setattr(machine, "_conda", fake)
    return fake


# ============================================================================ conda draft

HISTORY = """name: GEANT4
channels:
  - conda-forge
dependencies:
  - python=3.12
  - numpy
  - pip
  - Cmake
prefix: C:\\envs\\GEANT4
"""


def test_history_deps_drops_pip_and_stops_at_next_key():
    assert machine.history_deps(HISTORY.splitlines()) == ["python=3.12", "numpy", "Cmake"]


def test_yaml_scalar_quotes_special_values():
    assert machine.yaml_scalar("plain") == "plain"
    assert machine.yaml_scalar("a:b") == "'a:b'"
    assert machine.yaml_scalar("it's") == "'it''s'"


def test_pip_deps_keep_only_requested_pypi_packages():
    freeze = machine.parse_freeze(["Foo_Bar==1.0", "dep==2", "conda-pkg==3", "junk line"])
    pypi = machine.pypi_names([{"name": "foo_bar", "channel": "pypi"}, {"name": "dep", "channel": "pypi"},
                               {"name": "conda-pkg", "channel": "conda-forge"}])
    assert machine.pip_deps(["foo-bar", "conda-pkg"], pypi, freeze) == ["Foo_Bar==1.0"]


def test_build_spec_yaml_adds_pip_and_sorts():
    text = machine.build_spec_yaml("GEANT4", ["python=3.12", "Cmake", "numpy"], ["Foo==1"])
    assert text == ("name: GEANT4\nchannels:\n  - conda-forge\n  - nodefaults\ndependencies:\n"
                    "  - Cmake\n  - numpy\n  - pip\n  - python=3.12\n  - pip:\n      - Foo==1\n")
    assert "pip" not in machine.build_spec_yaml("x", ["numpy"], []).split("dependencies:")[1]


def draft_fake(inspect=None, fail=()):
    answers = {
        "env list --json": {"envs": ["C:\\miniconda3", "C:\\miniconda3\\envs\\GEANT4"]},
        "env export -n GEANT4 --from-history": HISTORY,
        "list -n GEANT4 --json": [{"name": "foo_bar", "channel": "pypi"}, {"name": "numpy", "channel": "conda-forge"},
                                  {"name": "indirect", "channel": "pypi"}],
        "run -n GEANT4 python -m pip freeze": "Foo_Bar==1.0\nindirect==2.0\nnumpy==2.0\n",
        "run -n GEANT4 python -m pip list --not-required --format=json": [{"name": "Foo_Bar"}],
    }
    if inspect is not None:
        answers["run -n GEANT4 python -m pip inspect"] = inspect
    return FakeConda(answers, fail)


def test_draft_spec_from_inspect(monkeypatch):
    install(monkeypatch, draft_fake({"installed": [
        {"requested": True, "metadata": {"name": "Foo_Bar"}},
        {"requested": False, "metadata": {"name": "indirect"}}]}))
    text = machine.draft_spec("GEANT4")
    assert "  - pip:\n      - Foo_Bar==1.0\n" in text and "indirect" not in text


def test_draft_spec_falls_back_to_pip_list(monkeypatch, capsys):
    install(monkeypatch, draft_fake(fail=["run -n GEANT4 python -m pip inspect"]))
    assert "      - Foo_Bar==1.0" in machine.draft_spec("GEANT4")
    assert "pip inspect unavailable" in capsys.readouterr().out


def test_draft_unknown_env_fails(monkeypatch):
    install(monkeypatch, draft_fake())
    with pytest.raises(machine.MachineError, match="'nope' not found"):
        machine.draft_spec("nope")


def draft_args(tmp_path, **kw):
    base = dict(name="GEANT4", out_dir=str(tmp_path), force=False, dry_run=False)
    base.update(kw)
    return argparse.Namespace(**base)


def test_cmd_draft_writes_skips_and_forces(tmp_path, monkeypatch, on_windows, capsys):
    install(monkeypatch, draft_fake({"installed": []}))
    assert machine.cmd_conda_draft(draft_args(tmp_path)) == 0
    spec = tmp_path / "GEANT4.yml"
    assert spec.read_text().startswith("name: GEANT4\n")
    assert machine.cmd_conda_draft(draft_args(tmp_path)) == 0
    assert "use --force" in capsys.readouterr().out
    assert machine.cmd_conda_draft(draft_args(tmp_path, force=True)) == 0
    assert any(n.startswith("GEANT4.yml.bak.") for n in os.listdir(tmp_path))


def test_cmd_draft_dry_run_prints_the_spec(tmp_path, monkeypatch, on_windows, capsys):
    install(monkeypatch, draft_fake({"installed": []}))
    assert machine.cmd_conda_draft(draft_args(tmp_path, dry_run=True)) == 0
    assert "name: GEANT4" in capsys.readouterr().out
    assert os.listdir(tmp_path) == []


def test_cmd_draft_rejects_a_bad_name(tmp_path, on_windows):
    assert machine.cmd_conda_draft(draft_args(tmp_path, name="a b")) == 2


def test_conda_commands_refuse_on_non_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(SystemExit) as e:
        machine.cmd_conda_draft(draft_args(tmp_path))
    assert e.value.code == 2
    with pytest.raises(SystemExit):
        machine.cmd_conda_restore(argparse.Namespace(name=None, reinstall=False))


# ============================================================================ conda restore

@pytest.fixture
def specs(tmp_path):
    d = tmp_path / "envs"
    d.mkdir()
    (d / "alpha.yml").write_text("name: alpha\ndependencies:\n  - numpy\n")
    (d / "beta.yml").write_text("name: beta\n")
    return d


def restore_fake(envs, sources=None, fail=()):
    return FakeConda({
        "config --show-sources --json": sources or {},
        "env list --json": {"envs": ["C:\\mc"] + [f"C:\\mc\\envs\\{e}" for e in envs]},
    }, fail)


def test_restore_creates_missing_and_skips_existing(specs, monkeypatch, capsys):
    fake = install(monkeypatch, restore_fake(["beta"]))
    assert machine.restore_envs(str(specs)) == 0
    assert f"env create -f {specs / 'alpha.yml'}" in fake.calls
    assert not any(c.startswith("env update") for c in fake.calls)
    assert "[SKIP] beta exists (use --update to sync)" in capsys.readouterr().out


def test_restore_update_syncs_existing(specs, monkeypatch):
    fake = install(monkeypatch, restore_fake(["alpha", "beta"]))
    assert machine.restore_envs(str(specs), update=True) == 0
    assert f"env update -n alpha -f {specs / 'alpha.yml'}" in fake.calls
    assert f"env update -n beta -f {specs / 'beta.yml'}" in fake.calls


def test_restore_dry_run_runs_nothing(specs, monkeypatch, capsys):
    fake = install(monkeypatch, restore_fake([]))
    assert machine.restore_envs(str(specs), dry_run=True) == 0
    assert fake.calls == ["config --show-sources --json", "env list --json"]
    assert "[WHATIF] alpha would run: conda env create" in capsys.readouterr().out


def test_restore_names_filter_and_unknown_name(specs, monkeypatch, capsys):
    fake = install(monkeypatch, restore_fake([]))
    assert machine.restore_envs(str(specs), names=["beta,nope"]) == 1
    assert any(c.startswith("env create") and "beta.yml" in c for c in fake.calls)
    assert not any("alpha.yml" in c for c in fake.calls)
    assert "no spec named 'nope'" in capsys.readouterr().out


def test_restore_name_mismatch_fails(specs, monkeypatch, capsys):
    (specs / "gamma.yml").write_text("name: other\n")
    install(monkeypatch, restore_fake(["alpha", "beta"]))
    assert machine.restore_envs(str(specs)) == 1
    assert "gamma.yml: name 'other' does not match file name 'gamma'" in capsys.readouterr().out


def test_restore_failed_create_counts(specs, monkeypatch, capsys):
    install(monkeypatch, restore_fake(["beta"], fail=["env create"]))
    assert machine.restore_envs(str(specs)) == 1
    assert "failed (exit code 1)" in capsys.readouterr().out


def test_restore_reinstall_success(specs, monkeypatch, capsys):
    fake = install(monkeypatch, restore_fake(["alpha", "alpha__old"]))
    assert machine.restore_envs(str(specs), names=["alpha"], reinstall_mode=True) == 0
    spec = specs / "alpha.yml"
    assert fake.calls[2:] == ["env remove -n alpha__old -y", "rename -n alpha alpha__old",
                              f"env create -f {spec}", "env remove -n alpha__old -y"]
    assert "reinstalled from" in capsys.readouterr().out


def test_restore_reinstall_failure_restores_backup(specs, monkeypatch, tmp_path, capsys):
    fake = install(monkeypatch, restore_fake(["alpha"], fail=["env create"]))
    assert machine.restore_envs(str(specs), names=["alpha"], reinstall_mode=True) == 1
    assert fake.calls[-1] == "rename -n alpha__old alpha"
    assert "env remove -n alpha -y" in fake.calls
    assert "previous env restored" in capsys.readouterr().out


def test_restore_reinstall_dry_run(specs, monkeypatch, capsys):
    fake = install(monkeypatch, restore_fake(["alpha"]))
    assert machine.restore_envs(str(specs), names=["alpha"], reinstall_mode=True, dry_run=True) == 0
    assert fake.calls == ["config --show-sources --json", "env list --json"]
    assert "[WHATIF] alpha would run: conda rename -n alpha alpha__old" in capsys.readouterr().out


def test_restore_stops_on_defaults_channel(specs, tmp_path, monkeypatch, capsys):
    rc = tmp_path / ".condarc"
    rc.write_text("channels: [defaults]\n")
    fake = install(monkeypatch, restore_fake([], sources={str(rc): {"channels": ["defaults"]}}))
    assert machine.restore_envs(str(specs)) == 1
    assert "--fix-channels" in capsys.readouterr().out
    assert not any(c.startswith("env") for c in fake.calls)


def test_restore_fix_channels(specs, tmp_path, monkeypatch, capsys):
    rc = tmp_path / ".condarc"
    rc.write_text("channels: [defaults]\n")
    answers = iter([{str(rc): {"channels": ["defaults"]}}, {str(rc): {"channels": ["conda-forge"]}}])
    fake = restore_fake(["alpha", "beta"])
    fake.answers["config --show-sources --json"] = lambda: json.dumps(next(answers))
    install(monkeypatch, fake)
    assert machine.restore_envs(str(specs), fix=True) == 0
    assert f"config --file {rc} --remove channels defaults" in fake.calls
    assert "config --set channel_priority strict" in fake.calls
    assert "conda-forge only" in capsys.readouterr().out


def test_cmd_restore_reinstall_needs_name(on_windows, capsys):
    args = argparse.Namespace(name=None, spec_dir=None, update=False, reinstall=True, fix_channels=False, dry_run=False)
    assert machine.cmd_conda_restore(args) == 1
    assert "--reinstall needs --name" in capsys.readouterr().out


def test_restore_parser_rejects_update_with_reinstall():
    with pytest.raises(SystemExit) as e:
        machine.build_parser().parse_args(["conda", "restore", "--update", "--reinstall"])
    assert e.value.code == 2


# ============================================================================ correction pass 1

def test_profile_utf16le_is_read_and_written_back_as_utf16le(tmp_path, repo):
    target = tmp_path / "profile.ps1"
    target.write_bytes(b"\xff\xfe" + "mine é\r\n".encode("utf-16-le"))
    assert machine.cmd_pwsh_profile(prof_args(target)) == 0
    data = target.read_bytes()
    assert data.startswith(b"\xff\xfe")
    assert data[2:].decode("utf-16-le") == ("mine é\n\n" + BLOCK + "\n").replace("\n", "\r\n")


def test_profile_ansi_without_bom_keeps_its_code_page(tmp_path, repo, monkeypatch):
    monkeypatch.setattr(machine, "ansi_encoding", lambda: "cp1252")
    target = tmp_path / "profile.ps1"
    target.write_bytes("# café\n".encode("cp1252"))
    assert machine.cmd_pwsh_profile(prof_args(target)) == 0
    assert target.read_bytes() == ("# café\n\n" + BLOCK + "\n").encode("cp1252")


def test_profile_utf8_bom_is_kept(tmp_path, repo):
    target = tmp_path / "profile.ps1"
    target.write_bytes(b"\xef\xbb\xbfmine\n")
    assert machine.cmd_pwsh_profile(prof_args(target)) == 0
    assert target.read_bytes() == b"\xef\xbb\xbf" + ("mine\n\n" + BLOCK + "\n").encode("utf-8")


def test_new_profile_gets_a_bom_only_for_windows_powershell(tmp_path, repo):
    ps51 = tmp_path / "WindowsPowerShell" / "profile.ps1"
    ps7 = tmp_path / "PowerShell" / "profile.ps1"
    assert machine.cmd_pwsh_profile(prof_args(ps51)) == 0
    assert machine.cmd_pwsh_profile(prof_args(ps7)) == 0
    assert ps51.read_bytes().startswith(b"\xef\xbb\xbf" + machine.BLOCK_BEGIN.encode())
    assert ps7.read_bytes().startswith(machine.BLOCK_BEGIN.encode())


def test_profile_that_cannot_be_decoded_fails(tmp_path, repo, monkeypatch, capsys):
    monkeypatch.setattr(machine, "ansi_encoding", lambda: "ascii")
    target = tmp_path / "profile.ps1"
    target.write_bytes(b"\xe9\xff")
    assert machine.cmd_pwsh_profile(prof_args(target)) == 1
    assert "[FAIL] cannot read" in capsys.readouterr().out
    assert target.read_bytes() == b"\xe9\xff"


def test_profile_failed_write_moves_the_backup_back(tmp_path, repo, monkeypatch, capsys):
    target = tmp_path / "profile.ps1"
    target.write_bytes(b"mine\n")

    def broken(path, text, fmt=None):
        open(path, "wb").write(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr(machine, "_write", broken)
    assert machine.cmd_pwsh_profile(prof_args(target)) == 1
    out = capsys.readouterr().out
    assert "[RESTORE]" in out and "[FAIL] cannot write" in out and "previous profile restored" in out
    assert target.read_bytes() == b"mine\n"
    assert sorted(os.listdir(tmp_path)) == ["profile.ps1", "repo"]


def test_profile_failed_create_fails(tmp_path, repo, monkeypatch, capsys):
    def broken(path, text, fmt=None):
        raise OSError("read-only")

    monkeypatch.setattr(machine, "_write", broken)
    assert machine.cmd_pwsh_profile(prof_args(tmp_path / "new.ps1")) == 1
    assert "[FAIL] cannot create" in capsys.readouterr().out


def test_set_windows_reports_a_failed_user_env_write(tmp_path, monkeypatch, capsys):
    class Broken(machine.JsonUserEnv):
        def set(self, name, value):
            raise PermissionError("access denied")

    monkeypatch.setattr(machine, "user_env", lambda: Broken(str(tmp_path / "u.json")))
    code = machine.set_windows(ns(dev_dir=str(tmp_path), g4_root=str(tmp_path)))
    out = capsys.readouterr().out
    assert code == 1
    assert "[FAIL] DEV_DIR: cannot write the User-scope value: access denied" in out
    assert "DEV_DIR" not in os.environ


class FakeKey:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_winreg(values, written):
    import types
    w = types.SimpleNamespace(HKEY_CURRENT_USER=1, KEY_SET_VALUE=2, REG_SZ=1, REG_EXPAND_SZ=2)
    w.OpenKey = lambda *a: FakeKey()

    def query(key, name):
        if name not in values:
            raise FileNotFoundError(name)
        return values[name]

    w.QueryValueEx = query
    w.ExpandEnvironmentStrings = lambda v: v.replace("%HOMEDRIVE%", "C:")
    w.SetValueEx = lambda key, name, reserved, kind, value: written.append((name, kind, value))
    return w


def test_registry_get_expands_reg_expand_sz(monkeypatch):
    values = {"DEV_DIR": ("%HOMEDRIVE%/DEV", 2), "G4_ROOT": ("%HOMEDRIVE%/G4", 1), "EMPTY": ("", 1)}
    monkeypatch.setitem(sys.modules, "winreg", fake_winreg(values, []))
    env = machine.RegistryUserEnv()
    assert env.get("DEV_DIR") == "C:/DEV"
    assert env.get("G4_ROOT") == "%HOMEDRIVE%/G4"
    assert env.get("EMPTY") is None and env.get("MISSING") is None


def test_registry_set_writes_reg_sz_and_survives_a_failed_broadcast(monkeypatch, capsys):
    written = []
    monkeypatch.setitem(sys.modules, "winreg", fake_winreg({}, written))

    def no_broadcast():
        raise OSError("no window station")

    monkeypatch.setattr(machine, "_broadcast_env_change", no_broadcast)
    machine.RegistryUserEnv().set("DEV_DIR", "D:/DEV")
    assert written == [("DEV_DIR", 1, "D:/DEV")]
    assert "[WARN] DEV_DIR saved, but the WM_SETTINGCHANGE broadcast failed" in capsys.readouterr().out


# ---------------------------------------------------------------- machine sync

import subprocess  # noqa: E402


def _git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def _clone_pair(tmp_path, name):
    """A bare origin with one commit and a clone of it; returns (origin, clone)."""
    origin = tmp_path / f"{name}.git"
    seed = tmp_path / f"{name}-seed"
    clone = tmp_path / name
    _git(tmp_path, "init", "--bare", "-q", str(origin))
    _git(tmp_path, "clone", "-q", str(origin), str(seed))
    for repo in (seed,):
        _git(repo, "config", "user.email", "t@example.com")
        _git(repo, "config", "user.name", "t")
    (seed / "a.txt").write_text("1")
    _git(seed, "add", "a.txt")
    _git(seed, "commit", "-q", "-m", "one")
    _git(seed, "push", "-q", "origin", "HEAD")
    _git(tmp_path, "clone", "-q", str(origin), str(clone))
    (seed / "a.txt").write_text("2")
    _git(seed, "commit", "-q", "-am", "two")
    _git(seed, "push", "-q", "origin", "HEAD")
    return seed, clone


@pytest.fixture
def sync_env(tmp_path, monkeypatch):
    _, repo = _clone_pair(tmp_path, "dotfiles")
    _, overlay = _clone_pair(tmp_path, "dotfiles-private")
    log = tmp_path / "steps.log"
    stub = tmp_path / "stub.py"
    stub.write_text("import sys\nopen(sys.argv[1], 'a').write(' '.join(sys.argv[2:]) + '\\n')\n")
    monkeypatch.setenv("MACHINE_SYNC_REPO", str(repo))
    monkeypatch.setenv("DOTFILES_PRIVATE", str(overlay))
    monkeypatch.setenv("MACHINE_SYNC_STEP", json.dumps([sys.executable, str(stub), str(log)]))
    return argparse.Namespace(repo=repo, overlay=overlay, log=log)


def _steps(env):
    return env.log.read_text().splitlines() if env.log.exists() else []


def test_sync_pulls_both_repos_then_rewires(sync_env, capsys):
    assert machine.main(["sync"]) == 0
    assert (sync_env.repo / "a.txt").read_text() == "2"
    assert (sync_env.overlay / "a.txt").read_text() == "2"
    assert _steps(sync_env) == ["bootstrap", "ai bootstrap", "homerepo link"]
    assert "[OK] sync done" in capsys.readouterr().out


def test_sync_dry_run_pulls_nothing(sync_env, capsys):
    assert machine.main(["sync", "--dry-run"]) == 0
    assert (sync_env.repo / "a.txt").read_text() == "1"
    assert _steps(sync_env) == ["bootstrap --dry-run", "ai bootstrap --dry-run", "homerepo link --dry-run"]
    assert "would: git -C" in capsys.readouterr().out


def test_sync_refuses_dirty_overlay(sync_env, capsys):
    (sync_env.overlay / "a.txt").write_text("local edit")
    assert machine.main(["sync"]) == 1
    err = capsys.readouterr().err
    assert "[FAIL] private overlay" in err and "uncommitted changes" in err
    assert (sync_env.repo / "a.txt").read_text() == "1"  # nothing pulled
    assert _steps(sync_env) == []


def test_sync_refuses_diverged_repo(sync_env, capsys):
    _git(sync_env.repo, "config", "user.email", "t@example.com")
    _git(sync_env.repo, "config", "user.name", "t")
    (sync_env.repo / "b.txt").write_text("x")
    _git(sync_env.repo, "add", "b.txt")
    _git(sync_env.repo, "commit", "-q", "-m", "local")
    assert machine.main(["sync"]) == 1
    assert "cannot fast-forward" in capsys.readouterr().err
    assert _steps(sync_env) == []


def test_sync_without_overlay_skips_homerepo(sync_env, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DOTFILES_PRIVATE", str(tmp_path / "absent"))
    assert machine.main(["sync"]) == 0
    assert _steps(sync_env) == ["bootstrap", "ai bootstrap"]
    out = capsys.readouterr().out
    assert "no private overlay" in out
