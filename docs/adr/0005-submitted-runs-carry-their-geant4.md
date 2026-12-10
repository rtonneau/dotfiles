# Submitted runs carry their Geant4 DLLs in the Binary snapshot

_ADR 0005, recorded 2026-11-22 (session 2026-11-22__g4-study-orket-submit)._

<!-- Format adapted from mattpocock-skills' domain-modeling (ADR-FORMAT.md): https://github.com/mattpocock/skills.git -->

An orket job inherits the daemon's PATH, not the submitter's, so a run submitted with a patched Geant4 install first on PATH (PFLASH's mf-ti) would load another install's DLLs than the one its stamp records. For Submitted runs, the Binary snapshot therefore also copies the DLLs of the Geant4 bin directory found at submission, and Windows loads them from the executable's folder first. The job then runs exactly the hashed DLLs, even if the install is rebuilt while the job waits in the queue. We rejected a per-job `path_prepend` in orket (an orket safety change, and a rebuild between submit and launch would go unseen) and one orket simulator per patch set (a register step per install). The cost is disk: one copy of the Geant4 DLLs per distinct build per Study.
