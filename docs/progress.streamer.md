# Streamer async-generator integration

Objective: resolve #104 while preserving the synchronous Streamer call and the existing element hook, without native asyncio use in Streamer or additional execution machinery.

- [x] Implement the approved hook extension and explicit generator closure using the existing Thread; publish one PR revision with documentation and regression coverage.
- [ ] Verify ordinary Core native CI and lifecycle regressions on the published revision.

Base: 530a6ae6b49a863b4a811290f8349c7c137bd0ed. The owner approved direct implementation after discussing the minimal diff. Stream and Thread/Future remain unchanged. No experimental benchmark or additional CI dispatch requested. Native verification is pending; do not merge before the existing gate.
