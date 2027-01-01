# Streamer async-generator integration

Objective: resolve #104 while preserving the synchronous Streamer call and the existing element hook, without native asyncio use in Streamer or additional execution machinery.

- [x] Implement the approved hook extension and explicit generator closure using the existing Thread; publish one PR revision with documentation and regression coverage.
- [ ] Verify ordinary Core native CI and lifecycle regressions on the published revision.

Base: 530a6ae6b49a863b4a811290f8349c7c137bd0ed. The owner approved direct implementation after discussing the minimal diff. Stream and Thread/Future remain unchanged. No experimental benchmark or additional CI dispatch requested. Native verification is pending; do not merge before the existing gate.

Native CI 52933430946, Python 3.11: TestStreamer.test_contract passed (including worker lifetime, invalid output and cancellation). The full suite failed later in TestView.test_mixed_sources: DataManager._update_observation raised RuntimeError, dictionary changed size during iteration. Use the same stable iteration pattern already present for initial delivery, across all three remaining values traversals under the existing RLock. Weak-reference callbacks may reenter on the same thread. No API, registry or lock changes. Existing View/Resource suite retained; repeat native CI pending. Python 3.13 result was still running at inspection.

Owner-directed scope correction: revert every DataManager production change in PR #110. CI 52934469339 passed with the temporary workaround, but does not certify the reverted revision. Investigate the registry mutation separately without further production changes; do not merge on stale CI evidence.

2027-01-01: CI 52936795986 verified the reverted Streamer-only revision on both Python versions. Core #114 merged as a5f050d; its independent deferred-retirement fix is retained unchanged in this merge. Face CI 52935472009 previously passed the native Socket/Callable path on 0ef1f55. Combined revision verification is pending.
