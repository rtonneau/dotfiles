---
description: Build and install a new Geant4 version on Windows (MSVC + vcpkg, Qt6, HDF5, zlib) and update the machine env
argument-hint: <version> [root holding geant4-v<v>-source] [data dir]
disable-model-invocation: true
---

Build and install Geant4 on this Windows machine. Arguments: `$ARGUMENTS`
(version, then optionally the root folder holding `geant4-v<v>-source`, then the dataset folder). Ask the user for whatever is missing; never assume layout.

Everything goes through `g4 build` (Windows only), always called from PowerShell as
`~/dotfiles/bin/g4.cmd build --action <a> --version <v> --root <root> --data-dir <data> [--vcpkg-root <p>]`
(plain `g4 build ...` once `bin/` is on `PATH`; from Git Bash, `~/dotfiles/bin/g4 build ...`).
`--dry-run` shows the commands without running them; `g4 build --help` lists every option.
`--version` takes `11.4.3` or `v11.4.3`; the trees are always `<root>\geant4-v<v>-source|-build|-install`. The source is flat: `geant4-v<v>-source\CMakeLists.txt`. The release tarball unpacks to `geant4-<v>/` (no `v`): unpack it into an empty staging folder and move its content into `geant4-v<v>-source\`.
`--vcpkg-root` defaults to `$env:DEV_DIR\vcpkg`; if `DEV_DIR` is unset, stop and tell the user to run `machine set` (`~/dotfiles/bin/machine.cmd` from PowerShell).

Dependencies and cmake flags live in `~/dotfiles/scripts/shared/build-geant4.features.json` (features hdf5, qt, zlib on; gdml off). To add a tool, edit that file (vcpkg package + cmake flags), never this command. Show the user the enabled features before building.

## Steps
1. **Preflight**: `--action check`. Exit 3 means installable tools are missing (the command lists them: cmake via winget, git via winget, vcpkg via clone + bootstrap). Ask the user with AskUserQuestion; only after a yes rerun the same call with `--install-missing`. Exit 1 means a problem only the user can fix (e.g. Visual Studio C++ workload, missing source): report it verbatim.
2. **Deps**: `--action deps` (run in background; Qt takes a while).
3. **Configure**: `--action configure`. Confirm the summary lists `GEANT4_USE_QT`, `GEANT4_USE_HDF5`, `GEANT4_USE_SYSTEM_ZLIB`.
4. **Build + install**: `--action build` (background, ~2400 targets). Logs: `<root>\geant4-v<v>-build\build.log` and `install.log`; search `FAILED:`, not `error`.
5. **Verify**: `lib/cmake/Geant4/Geant4Config.cmake` lists `hdf5` and `qt` and dataset paths under the data dir; `bin/G4analysis.dll` exists. Do not report success on configure alone.
6. **Machine env**: ask before changing user-scope variables. Then `machine set --g4-root <install>`, update the project's `.claude/.claude-project.json` by hand, list `Get-ChildItem Env:G4*` (e.g. `G4_DATA_OUTPUT` may point at the old install). Shells must be restarted. Run time needs `<vcpkg>\installed\x64-windows\bin` on `PATH`.

## Known pitfalls
- CMake 3.27 has no generator for VS 18: `g4 build` uses Ninja from VS inside the `vcvars64` environment (a bare `cmake --build` from PowerShell fails).
- HDF5 needs `-DHDF5_ROOT=<vcpkg>/installed/x64-windows` (already in the features file), otherwise `HDF5_hdf5_LIBRARY-NOTFOUND`; `-DHDF5_DIR` does not help.
- vcpkg `python-<v>-x64-1 was an extraction target, but it already exists` (harfbuzz): delete that folder under `vcpkg/downloads/tools/python/` and rerun `deps`.
- `MSVC_REDIST_DIR-NOTFOUND` warnings are CPack-only; ignore.
- **Moving datasets**: stop only your own build task (never kill all `cl`/`ninja`), `Move-Item`, rerun `configure` with the new `--data-dir` before building. Older installs keep the old path and lose their data: tell the user.
