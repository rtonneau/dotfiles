[← Back to the README](../README.md)

# Known limitations and troubleshooting

## Known limitations

Known and not fixed:

- **`.vscode/settings.json`** carries Windows-only Geant4/CMake/vcpkg settings
  that apply to every CMake project, and `templates.Author`. Edit them before
  linking it if you do not build Geant4 projects.
- **`shell/.bashrc`'s ssh-agent fallback** can start an extra agent in each
  shell when no keys load. On Windows it starts an agent that git's OpenSSH
  doesn't use. On Linux, `shell/systemd/ssh-agent.service` avoids this: with
  the unit running, shells use its fixed socket and start no agent. `bootstrap.sh`
  does not install the unit yet; follow the steps in its header.
- **Two patterns in `.gitignore_global` can't match.**
  `!.vscode/settings.json` has no effect after `.vscode/`, and an inline
  comment breaks the `Cargo.lock` line.
- **`bootstrap.ps1` rewrites the user `PATH` with variables expanded**, so an
  entry like `%G4_ROOT%\bin` becomes a fixed path.
- **The Geant4 doctor always runs** after `bootstrap.ps1`, and reports FAILs on
  machines without Geant4. Those are informational.
- **`bootstrap.sh` isn't marked executable in git.** Run it as
  `bash bootstrap.sh`.
- **Tests and CI:** `.github/workflows/test.yml` runs the node and pytest
  suites on every push. The installers' file-link behaviour is covered by tests
  against throwaway home folders, but the macOS branch of `bootstrap.sh` has
  never been run on macOS.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `[Refused] cannot create symlinks …` | Windows needs Developer Mode or an admin shell for symlinks. Turn on Developer Mode (Settings → System → For developers), open a new terminal, and rerun. Nothing was changed. |
| `[Refused] this repo is at '…' but must be cloned to '…\dotfiles'` | Move or re-clone the repo to `~/dotfiles`. |
| `[Refused] git is not installed` | Install git and rerun `bootstrap.sh`. |
| `[FAIL] … is a directory` | A folder sits where a config file should be linked. Move it away and rerun. |
| `[FAIL] …: it is not a link into this repo` during restore | You replaced the link with your own file after installing. Both copies were kept: the backup is still in `~/.dotfiles-backup/<stamp>/`. Merge them by hand. |
| `git push` over SSH fails on Linux/macOS with `C:/Windows/System32/OpenSSH/ssh.exe: not found` | `~/.gitconfig.windows` exists on that machine; delete it. It is only meant for Windows. |
| `git commit` fails with `code: not found` | VS Code isn't installed. Add `[core] editor = nano` to `~/.gitconfig.local`. |
| The script is blocked by execution policy | `powershell -ExecutionPolicy Bypass -File "$HOME\dotfiles\bootstrap.ps1"` |
| The Geant4 doctor reports FAILs | Informational unless you build Geant4 projects; see [Geant4 toolchain doctor](geant4.md). |
