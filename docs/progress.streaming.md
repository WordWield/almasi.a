# Streaming implementation progress

Owner approved the Roadmap on 2026-12-25. Each completed stage is merged before the next PR.

1. [ ] Replace Stream with the four-method passive channel, migrate File, Log and affected Core consumers, verify native tests and merge.
2. [ ] DataManager and Resource observation ownership, weak references and delivery. Merge separately.
3. [ ] Tracker, O and View. Merge separately.
4. [ ] HTTP, MCP and Socket. Merge separately.

Stage 1 base: 817b5d693af0914b3deb7296cbef8f5b51d5c426; prior working branch: 6880691ea31256ba611176baf29a9b01d9333c91. No implementation or verification yet.

Stage 1 production implementation: 59d4a2f9b5b782e1c62e0b91473148051bd3a181. Migrated and new native tests: 28044f31cd7bd991cce649f2979e3faf272c9b99. Native verification and merge remain pending. No later stage started.

PR #100 created. Native Core CI for revision a38e1cc62efcdd82de57a5bcbca653f92ad0fccb passed on Python 3.11 and 3.13: 33 classes, 317 methods each (run 51915728479). A follow-up style/symlink/format-contract adjustment requires fresh verification. Automatic Codex review started when PR opened; no discretionary review was requested.

Automatic Codex review on a38e1cc reported two P2 findings (partial trailing UTF-8; unbounded obsolete readiness notifications). Both addressed in this revision; native regression tests added. Merge pending fresh checks and review resolution.
