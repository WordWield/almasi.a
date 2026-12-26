# Streaming implementation progress

Owner approved the Roadmap on 2026-12-25. Each completed stage is merged before the next PR.

1. [ ] Replace Stream with the four-method passive channel, migrate File, Log and affected Core consumers, verify native tests and merge.
2. [ ] DataManager and Resource observation ownership, weak references and delivery. Merge separately.
3. [ ] Tracker, O and View. Merge separately.
4. [ ] HTTP, MCP and Socket. Merge separately.

Stage 1 base: 817b5d693af0914b3deb7296cbef8f5b51d5c426; prior working branch: 6880691ea31256ba611176baf29a9b01d9333c91. No implementation or verification yet.
