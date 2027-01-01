# Lifecycle parent and external URL

Owner-approved roadmap. Separate PRs per repository; native tests only on the final merge-ready PR revisions, no intermediate manual runs.

1. Core Lifecycle parent assignment and retirement: implemented as `__parent__`, native CI pending on renamed revision. Previous revision passed native CI run 53081651829 and automatic Codex review; those results do not establish acceptance of the renamed revision.
2. App Protocol/Transport: remove duplicated transport ownership and constructor parameter.
3. App composition: simplify registration and owner access; preserve readiness.
4. Dependent subclasses: migrate references and verify compatible contracts.
5. External URL: preserve startup-only Bus lookup, cascade local string composition, Protocol → Petal; reuse existing aggregation.
6. Final acceptance: API docs, minimal regression tests and final required CI.

Base Core revision: dc09d24f79415c6a3019d3b048fac1a2868308ba. No merge yet. Subsequent work must use the approved Core API.
