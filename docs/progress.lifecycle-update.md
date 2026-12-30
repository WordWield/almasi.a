# Lifecycle update implementation

Status: owner authorized implementation. Draft PR #107. Production implementation and native test scenarios committed; no step is marked complete until its required verification succeeds.

Objective: implement the accepted update contract in decisions.lifecycle.md, with no new runtime state, locks, threads, or Thread/Future APIs and unchanged stop().

## Roadmap

- [ ] 1. Extract _cascade, rename _change_child, preserve _invoke results and verify existing Lifecycle composition, execution destination, cancellation and rollback tests.
- [ ] 2. Implement update/__update__, admission locking, protected release, and the repeated-start fast path; verify sync/async results, errors, invalid lifetime, missing hook and argument forwarding.
- [ ] 3. Verify concurrency deterministically using existing Futures and Threads: concurrent updates, stop waits for an admitted update, repeated start returns the same lifetime without waiting, reject updates after cancellation/release begins, cancellation drains admitted work, failures do not strand locks; test inherited and dedicated destinations.
- [ ] 4. Verify top-down nested update and register/unregister during update, descendant errors, parent stop and cleanup ordering, restart, unexpected child/lifetime termination and release failures; preserve existing lifecycle guarantees. Do not introduce recursive ancestor operations.
- [ ] 5. Document the approved API in architecture.lifecycle.md, provide agent-facing examples and restrictions, run native Core CI on supported Python versions, and audit production diff against Culture.
- [ ] 6. Provide verified PR, exact production deltas, CI results and resolve substantiated review findings before merge eligibility. No automatic merge is included in this Roadmap.

All tests use the existing native Almasi Tester. Use deterministic Future barriers rather than timing-based assertions. Bound test waits to expose deadlocks. No App or Bus implementation in this Core Roadmap.

## Current iteration

- Core code: commit `3863250ea2a2469a4aad5d26836f1923f063c164`.
- Native test scenarios: commits `603e7c56a5798109a1db2957764816eb0446735d` and `0eed279c84ed4cf0ff91c5d6e1081e691b53328d`.
- Contract documentation: commit `68cd3204cfdc5f3b1082f0add5adf35205314cdf`.
- PR: https://github.com/WordWield/almasi.a/pull/107. Native CI and review remain unverified. Resume at step 1, verify existing regression tests, then verify the subsequent scenarios without duplicate CI runs when one result covers them.
- After Core acceptance, the owner wants to restore App-owned top-down change propagation, remove redundant upward notifications, publish the API after the completed cascade, then resume the original Roadmap. This is the follow-on consumer work, not part of Core acceptance.
