# Ideas are a separate store, not parked gps sessions

`/idea` keeps Ideas in `.work/idea/` (and `dotfiles/.work/idea/global/`), and Promotes them into a fresh `/gps start` session. We considered stopping gps sessions after `/gps plan` and keeping them as the backlog. We rejected that because gps owns `.work/sessions/` and forbids other tools from editing it, saving a plan on a GitHub project creates a branch, and gps tickets go stale over the months an Idea can sit in the backlog. The cost: an Idea is grilled twice, once at `/idea start` and again, more briefly, when it's Promoted.
