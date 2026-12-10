# Script managers are one Python codebase

_ADR 0007, recorded 2026-12-07 (session 2026-12-07__script-managers)._

<!-- Format adapted from mattpocock-skills' domain-modeling (ADR-FORMAT.md): https://github.com/mattpocock/skills.git -->

Every script was written twice, in bash for Linux and PowerShell for Windows, and each change had to be made in both. They are replaced by six Managers (`ai`, `homerepo`, `machine`, `g4`, `gitx`, `ocr`), written once in Python (3.10+, standard library only) and run by `bin/` launchers without pip or a venv. Python won over Node because it is preinstalled on Linux, macOS and the Pi, and the repo's other shared tools are already Python. Python won over a compiled binary because a binary needs a release step for each OS and architecture.

Consequence: Python becomes a prerequisite of the managers. `bootstrap.sh`/`bootstrap.ps1` stay in shell, link the files without Python, and skip the manager steps with a warning when Python is missing.
