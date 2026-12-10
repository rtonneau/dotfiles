"""Tests for scripts/managers/g4.py: the command lines `g4 build` makes (cmake flags from
the features file, vcpkg packages, patch-set checks, patched-source preparation, the
install marker) and the checks and fixes of `g4 doctor` on a faked machine. Tools,
vswhere, vcvars, junctions and the registry are faked (G4_ENV_STORE, monkeypatched
seams): nothing here builds, runs cmake or writes the real environment."""
import argparse
import json
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import g4  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    """Every test: Windows check off, no prompt, a JSON env store, no real processes."""
    monkeypatch.setattr(g4, "windows_only", lambda name="": None)
    monkeypatch.setattr(g4, "_can_prompt", lambda: False)
    monkeypatch.setenv("G4_ENV_STORE", str(tmp_path / "env-store.json"))
    # Fixes and installs write os.environ: setenv first so every name is restored afterwards.
    monkeypatch.setenv("PATH", os.environ.get("PATH", ""))
    for n in ("DEV_DIR", "G4_ROOT", "USER_VCPKG_ROOT", "HDF5_ROOT", "GEANT4_DATA_DIR"):
        monkeypatch.setenv(n, "")
        monkeypatch.delenv(n)

    def no_process(*a, **k):
        raise AssertionError(f"unexpected process: {a}")
    monkeypatch.setattr(g4, "_run", no_process)
    monkeypatch.setattr(g4, "_output", no_process)
    monkeypatch.setattr(g4, "_capture_msvc_env", no_process)
    monkeypatch.setattr(g4, "_make_junction", no_process)


def touch(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return path


def store_data(tmp_path):
    p = tmp_path / "env-store.json"
    return json.loads(p.read_text()) if p.exists() else {}


def write_store(tmp_path, user=None, machine=None):
    (tmp_path / "env-store.json").write_text(json.dumps({"User": user or {}, "Machine": machine or {}}))


# ============================================================================ CLI

def test_parser_refuses_abbreviations_and_unknown_actions(capsys):
    with pytest.raises(SystemExit) as e:
        g4.build_parser().parse_args(["build", "--act", "check", "--version", "1", "--root", "r", "--data-dir", "d"])
    assert e.value.code == 2
    with pytest.raises(SystemExit):
        g4.build_parser().parse_args(["build", "--action", "chk", "--version", "1", "--root", "r", "--data-dir", "d"])
    with pytest.raises(SystemExit):
        g4.build_parser().parse_args(["doctor", "--fi"])


def test_both_commands_refuse_off_windows(monkeypatch, capsys):
    import common
    monkeypatch.setattr(g4, "windows_only", common.windows_only)
    monkeypatch.setattr(common.sys, "platform", "linux")
    for argv in (["doctor"], ["build", "--action", "check", "--version", "1", "--root", "r", "--data-dir", "d"]):
        with pytest.raises(SystemExit) as e:
            g4.main(argv)
        assert e.value.code == 2
    assert "only works on Windows" in capsys.readouterr().err


# ============================================================================ build: arguments

def test_patch_args_checks(tmp_path):
    patch = touch(str(tmp_path / "fix.patch"), "--- a\n+++ b\n")
    with pytest.raises(g4.G4Error, match="--patches needs --patch-set"):
        g4.check_patch_args(None, [patch])
    with pytest.raises(g4.G4Error, match="--patch-set needs --patches"):
        g4.check_patch_args("mf", [])
    with pytest.raises(g4.G4Error, match="must use letters"):
        g4.check_patch_args("bad/name", [patch])
    with pytest.raises(g4.G4Error, match="patch not found"):
        g4.check_patch_args("mf", [str(tmp_path / "nope.patch")])
    assert g4.check_patch_args("mf-ti.2", [patch]) == [os.path.abspath(patch)]
    assert g4.check_patch_args(None, None) == []


def test_patch_arg_error_is_a_fail_line_before_any_work(tmp_path, capsys):
    code = g4.main(["build", "--action", "check", "--version", "11.4.3", "--root", str(tmp_path),
                    "--data-dir", str(tmp_path / "data"), "--patch-set", "mf"])
    assert code == 1
    assert "[FAIL] --patch-set needs --patches" in capsys.readouterr().out


def test_split_list_takes_repeats_and_commas():
    assert g4.split_list(["a.patch,b.patch", " c.patch ", ""]) == ["a.patch", "b.patch", "c.patch"]
    assert g4.split_list(None) == []


def test_plan_tree_names(tmp_path):
    root = str(tmp_path)
    p = g4.BuildPlan("v11.4.3", root, "D", "V")
    assert p.version == "11.4.3"
    assert p.src == p.pristine_src == os.path.join(root, "geant4-v11.4.3-source")
    assert p.bld == os.path.join(root, "geant4-v11.4.3-build")
    assert p.inst == os.path.join(root, "geant4-v11.4.3-install")
    q = g4.BuildPlan("11.4.3", root, "D", "V", "mf")
    assert q.pristine_src == os.path.join(root, "geant4-v11.4.3-source")
    assert q.src == os.path.join(root, "geant4-v11.4.3-mf-source")
    assert q.bld == os.path.join(root, "geant4-v11.4.3-mf-build")
    assert q.inst == os.path.join(root, "geant4-v11.4.3-mf-install")


# ============================================================================ build: features

FEATURES = {
    "core": {"cmake": ["-DCMAKE_INSTALL_PREFIX={install}", "-DCMAKE_TOOLCHAIN_FILE={vcpkg}/x.cmake",
                       "-DGEANT4_INSTALL_DATADIR={data}"]},
    "features": {
        "qt": {"enabled": True, "vcpkg": ["qtbase"], "cmake": ["-DGEANT4_USE_QT=ON"]},
        "gdml": {"enabled": False, "vcpkg": ["xerces-c"], "cmake": ["-DGEANT4_USE_GDML=ON"]},
        "hdf5": {"enabled": True, "vcpkg": ["hdf5[cpp,threadsafe]"], "cmake": ["-DHDF5_ROOT={vcpkg}/installed"]},
    },
}


def test_cmake_flags_and_packages_from_the_features_file(tmp_path):
    path = touch(str(tmp_path / "f.json"), json.dumps(FEATURES))
    cfg, enabled = g4.load_features(path)
    assert [n for n, _ in enabled] == ["qt", "hdf5"]
    plan = g4.BuildPlan("11.4.3", "R:\\G", "R:\\G\\data", "R:\\vcpkg")
    flags = g4.cmake_flags(plan, cfg, enabled)
    inst = g4.fwd(plan.inst)
    assert flags == [f"-DCMAKE_INSTALL_PREFIX={inst}", "-DCMAKE_TOOLCHAIN_FILE=R:/vcpkg/x.cmake",
                     "-DGEANT4_INSTALL_DATADIR=R:/G/data", "-DGEANT4_USE_QT=ON",
                     "-DHDF5_ROOT=R:/vcpkg/installed"]
    assert g4.vcpkg_packages(enabled) == ["qtbase:x64-windows", "hdf5[cpp,threadsafe]:x64-windows"]
    cmd = g4.configure_command(plan, "cmake.exe", flags)
    assert cmd[:7] == ["cmake.exe", "-G", "Ninja", "-S", plan.src, "-B", plan.bld]
    assert cmd[7:] == flags


def test_the_shipped_features_file_loads():
    cfg, enabled = g4.load_features()
    assert "-DCMAKE_BUILD_TYPE=Release" in cfg["core"]["cmake"]
    assert {"qt", "hdf5", "zlib"} <= {n for n, _ in enabled}


def test_unreadable_features_file_is_a_g4_error(tmp_path):
    with pytest.raises(g4.G4Error, match="cannot read"):
        g4.load_features(touch(str(tmp_path / "bad.json"), "{nope"))


def test_tok_uses_g4_root_then_dev_dir(tmp_path, monkeypatch):
    dev = tmp_path / "dev"
    monkeypatch.setenv("DEV_DIR", str(dev))
    monkeypatch.setenv("G4_ROOT", str(dev / "g4"))
    assert g4.tok(str(dev / "g4" / "bin")) == "${G4_ROOT}/bin"
    assert g4.tok(str(dev / "x" / "y.patch")) == "${DEV_DIR}/x/y.patch"
    assert g4.tok(str(dev)) == "${DEV_DIR}"
    assert g4.tok(str(tmp_path / "other")) == g4.fwd(str(tmp_path / "other"))


# ============================================================================ build: patched source

def patched_plan(tmp_path, patches=("a",)):
    root = tmp_path / "G"
    touch(str(root / "geant4-v11.4.3-source" / "CMakeLists.txt"))
    files = [touch(str(tmp_path / f"{n}.patch"), f"--- {n}\n") for n in patches]
    return g4.BuildPlan("11.4.3", str(root), str(root / "data"), str(tmp_path / "vcpkg"), "mf", files)


def test_patched_source_is_copied_patched_and_recorded(tmp_path, monkeypatch, capsys):
    plan = patched_plan(tmp_path, ("a", "b"))
    calls = []

    def fake_run(cmd, env=None, cwd=None, log=None):
        calls.append(cmd)
        if cmd[0] == "robocopy":
            os.makedirs(plan.src)
            return 1   # robocopy: 1 = files copied
        assert env["GIT_CEILING_DIRECTORIES"] == os.path.dirname(plan.src)
        return 0
    monkeypatch.setattr(g4, "_run", fake_run)
    g4.prepare_patched_source(plan, dry_run=False)
    assert calls[0][:3] == ["robocopy", plan.pristine_src, plan.src]
    assert [c[-1] for c in calls[1:]] == plan.patch_files
    assert calls[1][:6] == ["git", "-C", plan.src, "-c", "core.autocrlf=false", "apply"]
    record = json.loads(g4._read_text(os.path.join(plan.src, ".applied-patches.json")))
    assert record["patchSet"] == "mf" and len(record["patches"]) == 2
    assert "patch set 'mf' applied" in capsys.readouterr().out

    # Second call: same set -> up to date, nothing run.
    calls.clear()
    g4.prepare_patched_source(plan, dry_run=False)
    assert calls == [] and "patched source up to date" in capsys.readouterr().out


def test_patched_source_accepts_an_old_single_patch_record(tmp_path, monkeypatch, capsys):
    # PowerShell's ConvertTo-Json wrote a one-patch list as an object, not an array.
    plan = patched_plan(tmp_path)
    touch(os.path.join(plan.src, ".applied-patches.json"),
          json.dumps({"patchSet": "mf", "patches": plan.patch_list()[0]}))
    g4.prepare_patched_source(plan, dry_run=False)
    assert "patched source up to date" in capsys.readouterr().out


def test_patched_source_refuses_a_different_or_unknown_tree(tmp_path):
    plan = patched_plan(tmp_path)
    os.makedirs(plan.src)
    with pytest.raises(g4.G4Error, match="no .applied-patches.json"):
        g4.prepare_patched_source(plan, dry_run=False)
    touch(os.path.join(plan.src, ".applied-patches.json"),
          json.dumps({"patches": [{"file": "x", "sha256": "0" * 64}]}))
    with pytest.raises(g4.G4Error, match="different patch set"):
        g4.prepare_patched_source(plan, dry_run=False)


def test_patched_source_failures(tmp_path, monkeypatch):
    plan = patched_plan(tmp_path)
    monkeypatch.setattr(g4, "_run", lambda cmd, **k: 8 if cmd[0] == "robocopy" else 0)
    with pytest.raises(g4.G4Error, match="robocopy failed"):
        g4.prepare_patched_source(plan, dry_run=False)
    monkeypatch.setattr(g4, "_run", lambda cmd, **k: 0 if cmd[0] == "robocopy" else 1)
    with pytest.raises(g4.G4Error, match="partially patched"):
        g4.prepare_patched_source(plan, dry_run=False)


def test_patched_source_dry_run_changes_nothing(tmp_path, capsys):
    plan = patched_plan(tmp_path)
    g4.prepare_patched_source(plan, dry_run=True)
    out = capsys.readouterr().out
    assert "[WOULD RUN] robocopy" in out and "[WOULD RUN] git -C" in out and "[WOULD WRITE]" in out
    assert not os.path.exists(plan.src)


def test_build_info_marker(tmp_path, monkeypatch):
    plan = patched_plan(tmp_path)
    touch(os.path.join(plan.inst, "bin", "G4global.dll"), "dll")
    info = g4.build_info(plan, now="2026-12-07T10:00:00Z")
    assert info["markedBy"] == "g4 build"
    assert info["geant4Version"] == "11.4.3" and info["patchSet"] == "mf" and info["buildType"] == "Release"
    assert len(info["patches"]) == 1 and len(info["patches"][0]["sha256"]) == 64
    assert len(info["dlls"]["G4global.dll"]) == 64 and info["dlls"]["G4processes_core.dll"] is None
    assert list(info)[:2] == ["schemaVersion", "geant4Version"]
    pristine = g4.BuildPlan("11.4.3", plan.root, plan.data_dir, plan.vcpkg_root)
    assert g4.build_info(pristine)["patchSet"] is None and g4.build_info(pristine)["patches"] == []


# ============================================================================ build: whole flow

@pytest.fixture
def machine_tools(tmp_path, monkeypatch):
    """A machine with VS (vcvars64.bat, bundled ninja), cmake 3.30, vcpkg and a source tree."""
    vs = tmp_path / "VS"
    touch(str(vs / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"))
    touch(str(vs / "Common7" / "IDE" / "CommonExtensions" / "Microsoft" / "CMake" / "Ninja" / "ninja.exe"))
    vcpkg = tmp_path / "vcpkg"
    touch(str(vcpkg / "vcpkg.exe"))
    touch(str(vcpkg / "scripts" / "buildsystems" / "vcpkg.cmake"))
    root = tmp_path / "G"
    touch(str(root / "geant4-v11.4.3-source" / "CMakeLists.txt"))
    tools = {"cmake": "C:/cmake/cmake.exe", "git": "C:/git/git.exe", "winget": "C:/w/winget.exe"}
    monkeypatch.setattr(g4, "_vs_latest_path", lambda: str(vs))
    monkeypatch.setattr(g4, "_which", lambda name, path=None: tools.get(name))
    monkeypatch.setattr(g4, "_output", lambda cmd: "cmake version 3.30.1\n")
    monkeypatch.setattr(g4, "_capture_msvc_env", lambda bat: {"Path": "C:/msvc/bin", "INCLUDE": "C:/inc"})
    monkeypatch.setenv("DEV_DIR", str(tmp_path))
    runs = []

    def fake_run(cmd, env=None, cwd=None, log=None):
        runs.append(types.SimpleNamespace(cmd=cmd, env=env, cwd=cwd, log=log))
        return 0
    monkeypatch.setattr(g4, "_run", fake_run)
    return types.SimpleNamespace(vs=vs, vcpkg=vcpkg, root=root, tools=tools, runs=runs)


def build(m, action, *extra):
    return g4.main(["build", "--action", action, "--version", "11.4.3", "--root", str(m.root),
                    "--data-dir", str(m.root / "data"), *extra])


def test_check_passes_with_all_tools(machine_tools, capsys):
    assert build(machine_tools, "check") == 0
    out = capsys.readouterr().out
    assert "[OK] cmake 3.30.1" in out and "[OK] preflight passed" in out
    assert "data dir" in out and machine_tools.runs == []


def test_vcpkg_root_defaults_to_dev_dir_and_needs_it(machine_tools, monkeypatch, capsys):
    monkeypatch.delenv("DEV_DIR")
    assert build(machine_tools, "check") == 1
    assert "DEV_DIR is not set and --vcpkg-root not given" in capsys.readouterr().out
    assert build(machine_tools, "check", "--vcpkg-root", str(machine_tools.vcpkg)) == 0


def test_missing_tools_without_a_terminal_exit_3(machine_tools, capsys):
    del machine_tools.tools["cmake"]
    os.remove(machine_tools.vcpkg / "vcpkg.exe")
    assert build(machine_tools, "check") == 3
    out = capsys.readouterr().out
    assert "MISSING (installable): cmake (>= 3.16); vcpkg (clone + bootstrap into" in out
    assert "Rerun with --install-missing" in out and machine_tools.runs == []


def test_missing_tools_dry_run_still_needs_approval(machine_tools, capsys):
    del machine_tools.tools["cmake"]
    assert build(machine_tools, "configure", "--dry-run") == 3
    out = capsys.readouterr().out
    assert "[WOULD INSTALL] cmake (>= 3.16)" in out and "Rerun with --install-missing" in out
    assert "preflight passed" not in out and "[WOULD RUN]" not in out
    assert machine_tools.runs == []


def test_missing_tools_dry_run_installs_nothing(machine_tools, capsys):
    del machine_tools.tools["cmake"]
    assert build(machine_tools, "check", "--install-missing", "--dry-run") == 0
    assert "[WOULD INSTALL] cmake (>= 3.16)" in capsys.readouterr().out
    assert machine_tools.runs == []


def test_install_missing_runs_winget(machine_tools, monkeypatch, capsys):
    tools = machine_tools.tools
    cmake = tools.pop("cmake")

    def fake_run(cmd, **k):
        machine_tools.runs.append(cmd)
        tools["cmake"] = cmake   # "installed"
        return 0
    monkeypatch.setattr(g4, "_run", fake_run)
    assert build(machine_tools, "check", "--install-missing") == 0
    assert machine_tools.runs[0][:4] == ["winget", "install", "--id", "Kitware.CMake"]
    assert "[OK] installed cmake (>= 3.16)" in capsys.readouterr().out


def test_refresh_path_reads_machine_then_user_path(tmp_path):
    write_store(tmp_path, {"Path": "U:/user"}, {"PATH": "M:/machine"})
    g4._refresh_path()
    assert os.environ["PATH"] == "M:/machine;U:/user"


def test_unfixable_problems_exit_1(machine_tools, monkeypatch, capsys):
    monkeypatch.setattr(g4, "_vs_latest_path", lambda: None)
    assert build(machine_tools, "check") == 1
    assert "[FAIL] Visual Studio with the 'Desktop development with C++' workload not found" in capsys.readouterr().out


def test_deps_installs_the_enabled_packages(machine_tools, capsys):
    assert build(machine_tools, "deps") == 0
    cmd = machine_tools.runs[0].cmd
    assert cmd[0] == os.path.join(str(machine_tools.vcpkg), "vcpkg.exe") and cmd[1] == "install"
    assert "qtbase:x64-windows" in cmd and cmd[-1] == "--recurse"
    assert "xerces-c:x64-windows" not in cmd   # gdml is disabled


def test_configure_runs_cmake_in_the_msvc_env(machine_tools, capsys):
    assert build(machine_tools, "configure") == 0
    r = machine_tools.runs[0]
    assert r.cmd[0] == "C:/cmake/cmake.exe" and r.cmd[1:3] == ["-G", "Ninja"]
    assert "-DCMAKE_BUILD_TYPE=Release" in r.cmd
    assert r.env["INCLUDE"] == "C:/inc"
    path = r.env["PATH"].split(";")
    assert path[0].endswith(os.path.join("installed", "x64-windows", "bin"))
    assert path[1].endswith("Ninja") and path[2] == "C:/msvc/bin"
    assert os.path.isdir(machine_tools.root / "geant4-v11.4.3-build")


def test_configure_dry_run_creates_nothing(machine_tools, capsys):
    assert build(machine_tools, "configure", "--dry-run") == 0
    out = capsys.readouterr().out
    assert "[WOULD RUN] C:/cmake/cmake.exe -G Ninja" in out and "[WOULD CREATE]" in out
    assert machine_tools.runs == [] and not os.path.exists(machine_tools.root / "geant4-v11.4.3-build")


def test_configure_fails_on_cmake_error(machine_tools, monkeypatch, capsys):
    monkeypatch.setattr(g4, "_run", lambda cmd, **k: 1)
    assert build(machine_tools, "configure") == 1
    assert "[FAIL] configure failed (exit 1)" in capsys.readouterr().out


def test_build_needs_a_configured_tree(machine_tools, capsys):
    assert build(machine_tools, "build") == 1
    assert "not configured: run --action configure first" in capsys.readouterr().out


def test_build_logs_and_writes_the_marker(machine_tools, capsys):
    bld = machine_tools.root / "geant4-v11.4.3-build"
    touch(str(bld / "CMakeCache.txt"))
    os.makedirs(machine_tools.root / "geant4-v11.4.3-install")   # made by cmake --install
    assert build(machine_tools, "build") == 0
    b, i = machine_tools.runs
    assert b.cmd[1:] == ["--build", ".", "--config", "Release"] and b.cwd == str(bld)
    assert b.log == str(bld / "build.log") and i.log == str(bld / "install.log")
    marker = machine_tools.root / "geant4-v11.4.3-install" / "g4-build-info.json"
    data = json.loads(marker.read_text(encoding="utf-8"))
    assert data["markedBy"] == "g4 build" and data["sourceDir"] == "${DEV_DIR}/G/geant4-v11.4.3-source"


def test_build_dry_run_writes_no_marker(machine_tools, capsys):
    touch(str(machine_tools.root / "geant4-v11.4.3-build" / "CMakeCache.txt"))
    assert build(machine_tools, "build", "--dry-run") == 0
    assert "[WOULD WRITE]" in capsys.readouterr().out
    assert not (machine_tools.root / "geant4-v11.4.3-install").exists()


def test_msvc_env_without_ninja_fails(machine_tools, monkeypatch):
    os.remove(machine_tools.vs / "Common7" / "IDE" / "CommonExtensions" / "Microsoft" / "CMake" / "Ninja" / "ninja.exe")
    plan = g4.BuildPlan("11.4.3", str(machine_tools.root), "d", str(machine_tools.vcpkg))
    with pytest.raises(g4.G4Error, match="ninja not found"):
        g4.msvc_env(str(machine_tools.vs), plan)


# ============================================================================ doctor

@pytest.fixture
def box(tmp_path, monkeypatch):
    """A healthy faked machine; tests break one thing at a time."""
    vs_dir = tmp_path / "VS"
    touch(str(vs_dir / "Common7" / "IDE" / "CommonExtensions" / "Microsoft" / "CMake" / "Ninja" / "ninja.exe"))
    instances = [{"displayName": "VS 2026", "installationVersion": "18.9.1", "instanceId": "abc",
                  "installationPath": str(vs_dir)},
                 {"displayName": "VS 2022", "installationVersion": "17.1", "instanceId": "old",
                  "installationPath": str(tmp_path / "VS17")}]
    vcpkg = tmp_path / "dev" / "vcpkg"
    touch(str(vcpkg / "scripts" / "buildsystems" / "vcpkg.cmake"))
    os.makedirs(vcpkg / "installed" / "x64-windows" / "share" / "hdf5")
    canon = tmp_path / "dev" / "GEANT4"
    inst = canon / "geant4-v11.4.3-install"
    cfg = inst / "lib" / "cmake" / "Geant4"
    data = tmp_path / "data"
    touch(str(cfg / "Geant4ConfigVersion.cmake"), 'set(PACKAGE_VERSION "11.4.3")\n')
    touch(str(cfg / "Geant4LibraryDepends-release.cmake"))
    touch(str(cfg / "Geant4Config.cmake"),
          f'set(Geant4_DATASET_DESCRIPTIONS "G4NDL|G4NEUTRONHPDATA|{g4.fwd(str(data))}/G4NDL4.7|x;'
          f'G4EMLOW|G4LEDATA|{g4.fwd(str(data))}/G4EMLOW8.6|y")\n')
    os.makedirs(data / "G4NDL4.7")
    os.makedirs(data / "G4EMLOW8.6")
    touch(str(canon / "geant4-v11.4.3-source" / "CMakeLists.txt"))
    local = tmp_path / "local"
    touch(str(local / "CMakeTools" / "cmake-tools-kits.json"),
          json.dumps([{"name": "VS2026", "visualStudio": "abc"}, {"name": "GCC"}]))
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    repo = tmp_path / "repo"
    monkeypatch.setattr(g4, "REPO_DIR", str(repo))
    monkeypatch.setenv("DEV_DIR", str(tmp_path / "dev"))
    user = {"USER_VCPKG_ROOT": g4.fwd(str(vcpkg)), "HDF5_ROOT": g4.fwd(str(vcpkg / "installed/x64-windows/share/hdf5")),
            "G4_ROOT": str(inst), "GEANT4_DATA_DIR": str(data),
            "PATH": f"%USERPROFILE%\\bin;{inst / 'bin'};{vcpkg / 'installed' / 'x64-windows' / 'bin'}"}
    write_store(tmp_path, user, {"PATH": "C:\\Windows"})
    tools = {"pwsh": "C:\\PS\\7\\pwsh.exe", "cmake": "C:\\CMake\\bin\\cmake.exe"}
    monkeypatch.setattr(g4, "_vs_instances", lambda: instances)
    monkeypatch.setattr(g4, "_which", lambda name, path=None: tools.get(name))

    def output(cmd):
        return "7.5.0\n" if "pwsh" in cmd[0] else "cmake version 3.31.6\n\nCMake suite\n"
    monkeypatch.setattr(g4, "_output", output)
    junctions = []

    def junction(link, target):
        junctions.append((link, target))
        os.makedirs(link)
    monkeypatch.setattr(g4, "_make_junction", junction)
    return types.SimpleNamespace(tmp=tmp_path, vcpkg=vcpkg, inst=inst, canon=canon, data=data, user=user,
                                 tools=tools, instances=instances, local=local, repo=repo, junctions=junctions)


def doctor(*args):
    return g4.main(["doctor", *args])


def test_doctor_healthy_machine(box, capsys):
    assert doctor() == 0
    out = capsys.readouterr().out
    assert "g4 doctor (report only; rerun with --fix to repair)" in out
    for line in ("[OK   ] Visual Studio C++: VS 2026 18.9.1 (abc) at", "[OK   ] Ninja:",
                 "[OK   ] PowerShell 7: 7.5.0 (MSI/winget, C:\\PS\\7\\pwsh.exe)",
                 "[OK   ] CMake: 3.31.6 (C:\\CMake\\bin\\cmake.exe)", "[OK   ] vcpkg hdf5: installed (x64-windows)",
                 "[OK   ] USER_VCPKG_ROOT:", "[OK   ] HDF5_ROOT:", "[OK   ] G4_ROOT:",
                 "[OK   ] Geant4 build: version 11.4.3, build type(s): release",
                 "(2 datasets)", "[OK   ] install path:", "[OK   ] source path:",
                 "[OK   ] CMake kits: 2 kit(s), none stale", "Summary: 0 fail, 0 warn, 0 fixed"):
        assert line in out, line
    assert out.count("[OK   ] PATH: contains") == 2
    assert "[Toolchain]" in out and "[VS Code]" in out


def test_doctor_user_vcpkg_root_compares_paths_case_insensitively(box, capsys):
    box.user["USER_VCPKG_ROOT"] = g4.fwd(str(box.vcpkg)).upper() + "/"
    write_store(box.tmp, box.user, {"PATH": r"C:\Windows"})
    before = (box.tmp / "env-store.json").read_text()
    assert doctor("--fix") == 0
    out = capsys.readouterr().out
    assert "[OK   ] USER_VCPKG_ROOT:" in out and "[FIXED]" not in out
    assert (box.tmp / "env-store.json").read_text() == before


def test_doctor_fix_dry_run_exits_1_on_a_broken_machine(box, capsys):
    box.user["HDF5_ROOT"] = r"C:\bad"
    write_store(box.tmp, box.user, {})
    assert doctor("--fix", "--dry-run") == 1
    out = capsys.readouterr().out
    assert "[WOULD] HDF5_ROOT:" in out and "Summary: 0 fail, 0 warn, 0 fixed, 1 would be fixed" in out
    assert doctor("--fix", "--dry-run", "--search-roots", str(box.canon)) == 1


def test_doctor_report_only_finds_problems_and_changes_nothing(box, capsys):
    box.user.update(USER_VCPKG_ROOT="X:/elsewhere", HDF5_ROOT="C:\\bad\\hdf5", G4_ROOT="X:\\gone",
                    PATH="%USERPROFILE%\\bin;C:\\old\\geant4-v10-install\\bin")
    write_store(box.tmp, box.user, {"PATH": "C:\\Windows"})
    before = (box.tmp / "env-store.json").read_text()
    del box.tools["cmake"]
    box.instances.pop(0)   # the kit's VS is gone
    assert doctor() == 1
    out = capsys.readouterr().out
    assert "[FAIL ] USER_VCPKG_ROOT: is 'X:/elsewhere'" in out
    assert "[FAIL ] HDF5_ROOT: 'C:\\bad\\hdf5' (needs forward slashes" in out
    assert f"[FAIL ] G4_ROOT: 'X:\\gone' is not a Geant4 install; found {box.inst}" in out
    assert out.count("[FAIL ] PATH: missing") == 2
    assert "[WARN ] PATH: other Geant4 entry 'C:\\old\\geant4-v10-install\\bin' (does not exist)" in out
    assert "[FAIL ] CMake: cmake not on PATH" in out
    assert "[FAIL ] CMake kits: stale (VS not installed): VS2026" in out
    assert "Rerun with --fix" in out
    assert (box.tmp / "env-store.json").read_text() == before


def test_doctor_fix_repairs_env_and_keeps_the_raw_path(box, capsys):
    box.user.update(USER_VCPKG_ROOT="X:/elsewhere", HDF5_ROOT="C:\\bad", G4_ROOT="X:\\gone",
                    PATH="%USERPROFILE%\\bin")
    box.user.pop("GEANT4_DATA_DIR")
    write_store(box.tmp, box.user, {"PATH": "C:\\Windows"})
    assert doctor("--fix") == 0
    out = capsys.readouterr().out
    user = store_data(box.tmp)["User"]
    assert user["USER_VCPKG_ROOT"] == g4.fwd(str(box.vcpkg))
    assert user["HDF5_ROOT"].endswith("x64-windows/share/hdf5") and "\\" not in user["HDF5_ROOT"]
    assert user["G4_ROOT"] == str(box.inst)
    assert user["GEANT4_DATA_DIR"] == g4.fwd(str(box.data))
    parts = user["PATH"].split(";")
    assert parts[0] == "%USERPROFILE%\\bin", "existing entries and %VARS% are kept"
    assert parts[1] == os.path.normpath(str(box.inst / "bin")) and len(parts) == 3
    assert out.count("[FIXED]") == 6 and "Summary: 0 fail, 0 warn, 6 fixed" in out
    assert "fully quit VS Code" in out


def test_doctor_fix_appends_to_an_empty_user_path(box, capsys):
    box.user.pop("PATH")
    write_store(box.tmp, box.user, {})
    assert doctor("--fix") == 0
    assert store_data(box.tmp)["User"]["PATH"].split(";")[0] == os.path.normpath(str(box.inst / "bin"))


def test_doctor_fix_dry_run_changes_nothing(box, capsys):
    box.user.update(USER_VCPKG_ROOT="X:/elsewhere", PATH="")
    write_store(box.tmp, box.user, {})
    before = (box.tmp / "env-store.json").read_text()
    assert doctor("--fix", "--dry-run") == 1, "WOULD items are not fixed yet"
    out = capsys.readouterr().out
    assert "g4 doctor (fix mode, dry run)" in out
    assert "[WOULD] USER_VCPKG_ROOT: would: set to" in out and "[WOULD] PATH: would append" in out
    assert "3 would be fixed" in out
    assert (box.tmp / "env-store.json").read_text() == before


def test_doctor_fix_makes_canonical_junctions(box, tmp_path, monkeypatch, capsys):
    other = tmp_path / "E" / "GEANT4"
    os.makedirs(other.parent)
    os.rename(box.canon, other)
    real_inst = other / "geant4-v11.4.3-install"
    box.user["G4_ROOT"] = str(real_inst)
    write_store(box.tmp, box.user, {})
    assert doctor() == 1
    out = capsys.readouterr().out
    assert "[FAIL ] install path:" in out and "[FAIL ] source path:" in out and "source found at" in out
    assert box.junctions == []
    doctor("--fix")
    out = capsys.readouterr().out
    assert "[FIXED] install path: junction" in out and "[FIXED] source path: junction" in out
    assert box.junctions == [(str(box.canon / "geant4-v11.4.3-install"), str(real_inst)),
                             (str(box.canon / "geant4-v11.4.3-source"), str(other / "geant4-v11.4.3-source"))]


def test_doctor_without_dev_dir_fails_the_canonical_root(box, monkeypatch, capsys):
    monkeypatch.delenv("DEV_DIR")
    assert doctor() == 1
    assert "[FAIL ] canonical root: DEV_DIR is not set: run `machine set`" in capsys.readouterr().out


def test_doctor_finds_an_install_under_the_search_roots(box, capsys):
    box.user["G4_ROOT"] = ""
    write_store(box.tmp, box.user, {})
    doctor("--search-roots", str(box.tmp / "nowhere") + "," + str(box.canon))
    assert f"found {box.inst}" in capsys.readouterr().out
    doctor("--search-roots", str(box.tmp / "nowhere"))
    assert "none found under" in capsys.readouterr().out


def test_doctor_reports_missing_datasets_and_debug_only_builds(box, capsys):
    os.rmdir(box.data / "G4EMLOW8.6")
    cfg = box.inst / "lib" / "cmake" / "Geant4"
    os.rename(cfg / "Geant4LibraryDepends-release.cmake", cfg / "Geant4LibraryDepends-debug.cmake")
    assert doctor() == 1
    out = capsys.readouterr().out
    assert "is missing: G4EMLOW8.6" in out
    assert "[WARN ] Geant4 build: version 11.4.3, build type(s): debug" in out


def test_doctor_fix_prunes_stale_kits_with_a_backup(box, capsys):
    box.instances.pop(0)
    box.tools["ninja"] = "N:/ninja.exe"
    assert doctor("--fix") == 0
    out = capsys.readouterr().out
    assert "[FIXED] CMake kits: removed 1 stale kit(s)" in out
    kits_dir = box.local / "CMakeTools"
    assert json.loads((kits_dir / "cmake-tools-kits.json").read_text()) == [{"name": "GCC"}]
    assert any(n.startswith("cmake-tools-kits.json.bak.") for n in os.listdir(kits_dir))


def test_doctor_no_vs_skips_the_kit_check(box, monkeypatch, capsys):
    monkeypatch.setattr(g4, "_vs_instances", lambda: [])
    doctor()
    out = capsys.readouterr().out
    assert "[WARN ] CMake kits: skipped" in out and "none stale" not in out


def test_doctor_settings_json(box, monkeypatch, capsys):
    dot = touch(str(box.repo / ".vscode" / "settings.json"), '{\n  "cmake.x": "Q:/nowhere/x"\n}\n')
    user = touch(os.path.join(os.environ["APPDATA"], "Code", "User", "settings.json"), '{\n  "other": 1\n}\n')
    doctor()
    out = capsys.readouterr().out
    assert "[FAIL ] settings.json: not a symlink and differs from dotfiles" in out
    assert "[WARN ] settings path: 'Q:/nowhere/x' does not exist here" in out

    touch(user, g4._read_text(dot).replace("\n", "\r\n"))
    doctor()
    assert "[FAIL ] settings.json: plain copy instead of symlink" in capsys.readouterr().out

    def no_symlink(src, dst):
        raise OSError("privilege not held")
    monkeypatch.setattr(g4.os, "symlink", no_symlink)
    doctor("--fix")
    assert "[FAIL ] settings.json: symlink needs Developer Mode" in capsys.readouterr().out
    assert os.path.isfile(user), "the old file is moved back"

    linked = []
    monkeypatch.setattr(g4.os, "symlink", lambda src, dst: linked.append((src, dst)) or touch(dst, "x"))
    doctor("--fix")
    out = capsys.readouterr().out
    assert "[FIXED] settings.json: re-linked to dotfiles (old file kept as" in out
    assert linked == [(dot, user)]
    assert any(".bak." in n for n in os.listdir(os.path.dirname(user)))


# ============================================================================ registry seam

class FakeKey:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_winreg(values, written):
    w = types.SimpleNamespace(HKEY_CURRENT_USER=1, HKEY_LOCAL_MACHINE=3, KEY_SET_VALUE=2, KEY_QUERY_VALUE=1,
                              REG_SZ=1, REG_EXPAND_SZ=2)
    w.OpenKey = lambda *a: FakeKey()

    def query(key, name):
        if name not in values:
            raise FileNotFoundError(name)
        return values[name]
    w.QueryValueEx = query
    w.ExpandEnvironmentStrings = lambda v: v.replace("%USERPROFILE%", "C:\\Users\\me")
    w.SetValueEx = lambda key, name, reserved, kind, value: written.append((name, kind, value))
    return w


def test_registry_path_append_keeps_reg_expand_sz_and_vars(monkeypatch):
    import machine
    written = []
    monkeypatch.setitem(sys.modules, "winreg", fake_winreg({"Path": ("%USERPROFILE%\\bin;", 2)}, written))
    monkeypatch.setattr(machine, "_broadcast_env_change", lambda: None)
    g4.RegistryEnv().append_user_path("C:\\G4\\bin")
    assert written == [("Path", 2, "%USERPROFILE%\\bin;C:\\G4\\bin")]


def test_registry_path_append_creates_a_missing_path(monkeypatch):
    import machine
    written = []
    monkeypatch.setitem(sys.modules, "winreg", fake_winreg({}, written))
    monkeypatch.setattr(machine, "_broadcast_env_change", lambda: None)
    g4.RegistryEnv().append_user_path("C:\\G4\\bin")
    assert written == [("Path", 2, "C:\\G4\\bin")]


def test_registry_get_expands_for_reading(monkeypatch):
    monkeypatch.setitem(sys.modules, "winreg", fake_winreg({"Path": ("%USERPROFILE%\\bin", 2)}, []))
    assert g4.RegistryEnv().get("Path", "User") == "C:\\Users\\me\\bin"
    assert g4.RegistryEnv().get("Nope", "Machine") is None


def test_os_errors_become_a_fail_line(box, monkeypatch, capsys):
    def boom(*a, **k):
        raise PermissionError("denied")
    monkeypatch.setattr(g4, "_vs_instances", boom)
    assert doctor() == 1
    assert "[FAIL] g4 doctor: denied" in capsys.readouterr().out


def test_namespace_defaults_are_complete():
    a = g4.build_parser().parse_args(["doctor"])
    assert a == argparse.Namespace(command="doctor", fix=False, canonical_root=None, search_roots=None,
                                   dry_run=False, func=g4.cmd_doctor)
