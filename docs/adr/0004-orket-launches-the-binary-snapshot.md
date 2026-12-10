# orket launches the Binary snapshot; g4-study sync completes the stamp

_ADR 0004, recorded 2026-11-19 (session 2026-11-19__g4-study-orket-runs)._

<!-- Format adapted from mattpocock-skills' domain-modeling (ADR-FORMAT.md): https://github.com/mattpocock/skills.git -->

To free the agent session from following long simulation runs, `g4-study submit` hands an approved Run plan to orket. orket launches the Binary snapshot exe itself, not the `g4-study` wrapper through pwsh, so its approved-hash and typed-argv checks still apply to the real program. The cost is that provenance is split: `submit` writes the stamp before launch (`status: submitted`, with the orket job id), and a later `g4-study sync`, run on the user's request, completes it from orket's attempt data (exit code, times, peak memory, captured stdout). We rejected the alternatives: wrapping pwsh (it bypasses orket's executable trust) and an on-finish hook in orket (it runs a second program).
