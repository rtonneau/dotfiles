# The public repo starts a fresh history; private data lives in an overlay repo

_ADR 0008, recorded 2026-12-10 (session 2026-12-10__public-release-cleanup)._

<!-- Format adapted from mattpocock-skills' domain-modeling (ADR-FORMAT.md): https://github.com/mattpocock/skills.git -->

The private history (513 commits) holds a university IP and login, tailnet host names, machine paths and gps session logs, scattered too widely to rewrite out reliably. So the public `dotfiles` repo starts from one cleaned snapshot commit, the old repo is kept private as `dotfiles-archive`, and per-device data (HOMEREPO stores, machine notes, per-machine git settings) moves to a Private overlay repo (`~/dotfiles-private`, override `DOTFILES_PRIVATE`) that the public code reads when present. A submodule was rejected because public readers would see an unreachable link; rewriting history with filter-repo was rejected because one miss leaks.

Consequence: commits and gps sessions from before the switch are only in `dotfiles-archive`. Later gps sessions are committed to the public repo, as gps needs (it cannot commit into an ignored `.work/sessions/`), and the Privacy guard scans them too.
