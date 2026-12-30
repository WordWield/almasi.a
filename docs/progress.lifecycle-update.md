# Lifecycle update implementation

Status: complete. PR #107 merged.

Objective: implement the accepted update contract in decisions.lifecycle.md, with no new runtime state, locks, threads, or Thread/Future APIs and unchanged stop().

## Roadmap

- [x] 1. Extract _cascade, rename _change_child, preserve _invoke results and verify existing Lifecycle composition, execution destination, cancellation and rollback tests.
- [x] 2. Implement update/__update__, admission locking, protected release, and the repeated-start fast path; verify sync/async results, errors, invalid lifetime, missing hook and argument forwarding.
- [x] 3. Verify concurrency deterministically using existing Futures and Threads: concurrent updates, stop waits for an admitted update, repeated start returns the same lifetime without waiting, reject updates after cancellation/release begins, cancellation drains admitted work, failures do not strand locks; test inherited and dedicated destinations.
- [x] 4. Verify top-down nested update and register/unregister during update, descendant errors, parent stop and cleanup ordering, restart, unexpected child/lifetime termination and release failures; preserve existing lifecycle guarantees. Do not introduce recursive ancestor operations.
- [x] 5. Document the approved API in architecture.lifecycle.md, provide agent-facing examples and restrictions, run native Core CI on supported Python versions, and audit production diff against Culture.
- [x] 6. Provide verified PR, exact production deltas, CI results and resolve substantiated review findings before merge eligibility. No automatic merge is included in this Roadmap.

All tests use the existing native Almasi Tester. Use deterministic Future barriers rather than timing-based assertions. Bound test waits to expose deadlocks. No App or Bus implementation in this Core Roadmap.

## Current iteration

- Core code: commit `3863250ea2a2469a4aad5d26836f1923f063c164`.
- Native test scenarios: commits `603e7c56a5798109a1db2957764816eb0446735d` and `0eed279c84ed4cf0ff91c5d6e1081e691b53328d`.
- Contract documentation: commit `68cd3204cfdc5f3b1082f0add5adf35205314cdf`.
- PR: https://github.com/WordWield/almasi.a/pull/107. Native CI [52698011601](https://github.com/WordWield/almasi.a/actions/runs/52698011601) passed on Python 3.11 and 3.13, 33 suites and 325 methods each, including all five TestLifecycle methods and cleanup. Steps 1–3 verified by this single run; no repeat of the same revision is necessary. Step 4 remains open pending the additional nested retirement and restart scenario. No review feedback was present when checked; formal review not yet performed.
- After Core acceptance, the owner wants to restore App-owned top-down change propagation, remove redundant upward notifications, publish the API after the completed cascade, then resume the original Roadmap. This is the follow-on consumer work, not part of Core acceptance.

- Step 4: extend the native update suite with parent stop while a child update is admitted, release order, and restart of the same child composition on both inherited and dedicated destinations. Production source unchanged in this cycle. Iteration start: `50851b78e865e3627239c5bcf47af27633e0054f`. Verify this added scenario in the next CI run before marking step 4 complete.

- Steps 4–5 verified by CI [52702075023](https://github.com/WordWield/almasi.a/actions/runs/52702075023) on a628ef67d0474e771ff5f800f5b9ff29b810a48b: Python 3.11 and 3.13, 33 suites and 325 methods each, native cleanup successful. Additional parent-stop/restart scenario included in test_update. Production diff unchanged: +69/-27 in lib/lifecycle.py, net +42; stop, Thread and Future unchanged. Contract and usage documented. Reviewed actual production patch. No reviews, comments or inline threads present at inspection. Step 6 awaits the mandatory before-merge owner choice; no merge performed. Iteration start a628ef67d0474e771ff5f800f5b9ff29b810a48b; documentation-only update follows. Reuse the code-identical CI evidence; recheck GitHub required checks before merge.

- Step 6 complete: owner explicitly declined additional Codex review and authorized merge. Current-head CI 52705137761 passed; Python 3.11 and 3.13 checks successful, optional benchmark skipped. Branch metadata reports no required status contexts and no repository rulesets; detailed protection endpoint denied access (403). No existing review feedback or threads. GitHub confirmed merge c6327a0cfeae266faacd560f8ba8c5a76b4c12b1. Resume App/Bus simplification from this merged Core contract.
