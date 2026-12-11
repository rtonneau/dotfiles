# Project aliases live in the HOMEREPO store, not in the public overrides

_ADR 0009, recorded 2026-12-11 (session 2026-12-11__homerepo-list-and-remove)._

<!-- Format adapted from mattpocock-skills' domain-modeling (ADR-FORMAT.md): https://github.com/mattpocock/skills.git -->

Project aliases used to be the `aliases` key of the public `scripts/shared/projects.json`, shared by every machine, but which short names a user wants depends on the user and the device. They now live in an Aliases table (`| Alias | Project |`) in each user's HOMEREPO store `AGENTS.md` in the private overlay (ADR 0008), so agents reading the router see them, and `homerepo alias` / `unalias` commit them like `homerepo add` does. `homerepo find` no longer reads the public key, so without the overlay there are no aliases, and existing aliases are re-added on each device by hand.
