# Lifecycle parent and external URL

Owner-approved roadmap. Separate PRs per repository; native tests only on the final merge-ready PR revisions, no intermediate manual runs.

1. Core Lifecycle parent assignment and retirement: complete. Core #112 merged as d2dcf5a38d7de72ed3a5ae1bcacdd8df09f9c608 after successful CI 53082607581. `__parent__` precedes `__children__` in a separate group. Owner declined additional Codex review.
2. App Protocol/Transport: implementation published in App #46; verified native CI pending.
3. App composition: replaced redundant transport references with `__parent__` and removed the constructor argument. Existing acquisition order remains; verified native CI pending.
4. Dependent subclasses: coordinated PRs opened, required CI pending. [App #46](https://github.com/WordWield/almasi.app/pull/46), [HTTP #25](https://github.com/WordWield/almasi.http/pull/25), [MCP #29](https://github.com/WordWield/almasi.mcp/pull/29), [Bus #24](https://github.com/WordWield/almasi.bus/pull/24), [Socket #4](https://github.com/WordWield/almasi.socket/pull/4), [Docker #8](https://github.com/WordWield/almasi.docker/pull/8), [Project #40](https://github.com/WordWield/almasi.project/pull/40), [Platform #29](https://github.com/WordWield/almasi.platform/pull/29).
5. External URL: pending. Preserve startup-only Bus lookup, cascade local string composition, Protocol → Petal; reuse existing aggregation.
6. Final acceptance: pending.

The dependent CI workflows pin the matching source commits. Preserve those commits with merge commits when merging the coordinated set. No dependent PR is merged yet. Production delta across Core and dependent changes is -1 line (+7 Core, -5 App, -3 HTTP, zero elsewhere). No manual test runs. Native CI runs automatically on PR opening.

Follow-up: owner approved exclusive native registration and removal of the redundant Core membership scan. Implementation prepared in a separate PR; dependent PRs remain independently pinned to the first approved Core revision until coordinated acceptance. App shutdown symmetry is under investigation, not yet implemented.
