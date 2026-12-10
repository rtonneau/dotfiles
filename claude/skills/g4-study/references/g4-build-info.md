# `g4-build-info.json`: Geant4 install identity marker

One JSON file at the root of a Geant4 install (`<install>/g4-build-info.json`,
beside `bin/`, `lib/`, `include/`). It records what the install was built from,
especially the **patch set**: which patches, with which content. Nothing in a
plain Geant4 install tells a patched build from a pristine one, so without the
marker two installs of the same version cannot be told apart.

## Who writes it

| Writer | When | `markedBy` |
|---|---|---|
| `~/dotfiles/bin/g4.cmd build --action build` | after every successful install (patched or not) | `g4 build` (`build-geant4.ps1` before the port to `g4 build`) |
| `g4-study.ps1 mark <installDir> ...` | once, for an install built before markers existed | `g4-study mark` |

`mark` refuses to replace an existing marker without `--force`. It reads the
version from `lib/cmake/Geant4/Geant4ConfigVersion.cmake` when `--version` is
omitted, and refuses a `--version` that contradicts that file.

## Who reads it

`g4-study.ps1 run` (and `analyze`) find the Geant4 DLL directory the child will
load from: the executable's own directory first (the `--target`'s with a
launcher), then `PATH` in order, keeping the first directory that holds
`G4global.dll`. The install is that directory's parent
when it is named `bin`. The stamp's `geant4` block then holds:

```json
"geant4": {
  "installDir": "${DEV_DIR}/GEANT4/geant4-v11.4.3-mf-ti-install",
  "binDir": "${DEV_DIR}/GEANT4/geant4-v11.4.3-mf-ti-install/bin",
  "version": "11.4.3",
  "marker": { "...": "the marker content, or null when the install has none" },
  "dlls": { "G4global.dll": "<sha256>", "G4processes_core.dll": "<sha256>" },
  "dllsMatchMarker": true
}
```

- `marker: null`: the install is **Unmarked** and its patch set is unknown. Mark it.
- `dllsMatchMarker: false`: the marker is **Stale**. The install was rebuilt (or
  its DLLs replaced) after marking, so the marker may no longer describe it.
  Rebuild the marked sources, or re-mark with `mark --force`. It is `null` when the
  marker has no `dlls`.
- `geant4: null`: no `G4global.dll` was found. This is normal for analysis tools.

`run` refuses (exit 1, before anything is written) an Unmarked install, a Stale
marker or no Geant4 at all. `--allow-unmarked` turns each refusal into a warning,
and the stamp records it as `allowUnmarked: true` (`false` otherwise). `analyze`
only warns. An install, exe or target under a `.scratch/` folder gives a warning:
build kernels for results outside `.scratch`, or mark them first.

## Schema (version 1)

| Key | Type | Meaning |
|---|---|---|
| `schemaVersion` | int | `1` |
| `geant4Version` | string | e.g. `11.4.3` (no `v`) |
| `sourceDir` | string or null | source tree the install was built from, tokenized (`${DEV_DIR}/...`); for a patched build, the patched copy. `null` when `mark` was not given `--source` |
| `patchSet` | string or null | patch-set name, also the install-name suffix (`geant4-v<X>-<patchSet>-install`); `null` = pristine |
| `patches` | array | `[{ "file": "<tokenized path>", "sha256": "<hex>" }]` in application order; empty when pristine |
| `buildType` | string | CMake build type, `Release` from `g4 build` |
| `builtAt` | UTC ISO-8601 | install time (`g4 build`), or the `bin/G4global.dll` modification time (`mark`) |
| `markedAt` | UTC ISO-8601 | when the marker was written |
| `markedBy` | string | `g4 build`, `g4-study mark`; older markers keep `build-geant4.ps1` (before the port to `g4 build`) or `study g4-mark` (before the rename). Informational only: no reader depends on it |
| `dlls` | object | SHA-256 of `bin/G4global.dll` and `bin/G4processes_core.dll` at marking time |

Patch `sha256` is the patch file's hash, so editing a patch file after the build
shows up as a mismatch when the file is hashed again; the marker keeps the hash it
was built with.

## Naming convention

- Pristine: `${DEV_DIR}/GEANT4/geant4-v<X>-install` (what `G4_ROOT` normally points to).
- Patched: `${DEV_DIR}/GEANT4/geant4-v<X>-<patchSet>-install`, built by
  `g4 build --patch-set <patchSet> --patches <a.patch>,<b.patch>` from the
  copy `geant4-v<X>-<patchSet>-source` (the pristine source stays untouched;
  `.applied-patches.json` in the copy records what was applied and a different
  patch list for the same name is refused).

A run uses a patched install by putting its `bin/` first on `PATH` (as the
project runners do with `-Geant4Bin`); the stamp then records that install.
