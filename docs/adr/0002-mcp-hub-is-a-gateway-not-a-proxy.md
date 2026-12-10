# The MCP hub is a gateway, not a proxy

_ADR 0002, recorded 2026-11-18 (session 2026-11-18__mcp-hub)._

<!-- Format adapted from mattpocock-skills' domain-modeling (ADR-FORMAT.md): https://github.com/mattpocock/skills.git -->

`mcp-hub` exposes a few tools of its own (`list_servers`, `describe`, `call`, `reconnect` and the management tools) and starts each Hub-served server only when it is first used. We rejected a proxy that re-exposes every server's tools natively, because it has to start every server at launch, so a closed app or a slow package would delay or break the clients, and the full set of tool schemas would fill the context in Codex, which has no deferred tools. The cost is that agents reach those tools through `describe` and `call` instead of native schemas; a server that needs native tools is marked direct (`"direct": true`) and registered in the clients as before.
