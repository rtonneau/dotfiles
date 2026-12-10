# The Linux setup-dev-env sets only DEV_DIR, and DEV_DIR is optional

_ADR 0004, recorded 2026-11-25 (session 2026-11-25__linux-setup-dev-env)._

<!-- Format adapted from mattpocock-skills' domain-modeling (ADR-FORMAT.md): https://github.com/mattpocock/skills.git -->

On Linux, `scripts/linux/setup-dev-env` and `claude/hooks/check-env` handle only `DEV_DIR`, and an unset `DEV_DIR` is a WARN, not a FAIL. This breaks the rule that a port keeps the Windows script's options. We chose it because Linux machines such as the Raspberry Pi have no Geant4 tree and use `DEV_DIR` only as a projects root (`p`, `proj-find`), so requiring `G4_ROOT` or the vcpkg/`GEANT4/SIM` markers would make every session fail. Consequence: `G4_ROOT` and `STUDIES_ROOT` still have to be exported by hand on a Linux Geant4 machine, and `claude-init-project` keeps its own Geant4 checks.
