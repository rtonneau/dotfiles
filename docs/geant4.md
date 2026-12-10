[← Back to the README](../README.md)

# Geant4 toolchain doctor (Windows)

`g4 doctor` (`bin/g4.cmd`, Windows only) checks that the machine can configure, build and run
Geant4 applications with the shared VS Code settings. It checks:

- MSVC, Ninja, PowerShell 7 and CMake
- a standalone vcpkg with `hdf5`
- `G4_ROOT` and `GEANT4_DATA_DIR`, including every dataset
- `PATH` entries for the Geant4 and vcpkg DLLs
- the canonical `$env:DEV_DIR\GEANT4` paths
- stale CMake Tools kits, and whether VS Code `settings.json` is still linked

```powershell
g4 doctor                                    # report only (also run by bootstrap.ps1)
g4 doctor --fix                              # apply safe, reversible fixes
g4 doctor --fix --dry-run                    # show the fixes, apply none
g4 doctor --canonical-root D:\GEANT4         # override the default $env:DEV_DIR\GEANT4
g4 doctor --search-roots D:\GEANT4,E:\GEANT4 # where to look if G4_ROOT is wrong
```

What `--fix` changes:

- It sets user-scope environment variables, appends to the user `PATH` (the raw
  registry value, so `%VARS%` entries stay unexpanded) and creates directory
  junctions.
- It prunes stale CMake kits, keeping a copy of the kits file as
  `cmake-tools-kits.json.bak.<stamp>`.
- It re-links `settings.json` only when the file is identical to the repo
  version, and keeps the old file as `settings.json.bak.<stamp>`.

Each line of the report is `[OK]`, `[FIXED]`, `[WARN]`, `[FAIL]` or
`[INFO]` (`[WOULD]` with `--dry-run`), and `g4 doctor` exits 1 if anything is still failing. After fixes,
fully quit VS Code, reopen your terminals, and run **CMake: Delete Cache and
Reconfigure**.
