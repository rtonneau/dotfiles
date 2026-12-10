---
bump: minor
floor: patch
---

- Linux: new `shell/systemd/ssh-agent.service` runs one ssh-agent on a fixed socket (`$XDG_RUNTIME_DIR/ssh-agent.socket`). `shell/.bashrc` uses that socket when it exists and loads keys into it; without the unit it starts an agent as before.
- Linux: an interactive login prints a reminder (`ssh-add`) when the agent still has no key.
