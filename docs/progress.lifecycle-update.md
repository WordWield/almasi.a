# Lifecycle update implementation

Status: proposed Roadmap, awaiting owner approval. No production changes.

Objective: implement the accepted update contract in decisions.lifecycle.md, with no new runtime state, locks, threads, or Thread/Future APIs and unchanged stop().

## Roadmap

- [ ] 1. Extract _cascade, rename _change_child, preserve _invoke results and verify existing Lifecycle composition, execution destination, cancellation and rollback tests.
- [ ] 2. Implement update/__update__, admission locking, protected release, and the repeated-start fast path; verify sync/async results, errors, invalid lifetime, missing hook and argument forwarding.
- [ ] 3. Verify concurrency deterministically using existing Futures and Threads: concurrent updates, stop waits for an admitted update, repeated start returns the same lifetime without waiting, reject updates after cancellation/release begins, cancellation drains admitted work, failures do not strand locks; test inherited and dedicated destinations.
- [ ] 4. Verify top-down nested update and register/unregister during update, descendant errors, parent stop and cleanup ordering, restart, unexpected child/lifetime termination and release failures; preserve existing lifecycle guarantees. Do not introduce recursive ancestor operations.
- [ ] 5. Document the approved API in architecture.lifecycle.md, provide agent-facing examples and restrictions, run native Core CI on supported Python versions, and audit production diff against Culture.
- [ ] 6. Provide verified PR, exact production deltas, CI results and resolve substantiated review findings before merge eligibility. No automatic merge is included in this Roadmap.

All tests use the existing native Almasi Tester. Use deterministic Future barriers rather than timing-based assertions. Bound test waits to expose deadlocks. No App or Bus implementation in this Core Roadmap.
