# Lifecycle convergence roadmap

Objective: implement the agreed universal idempotence in Lifecycle and remove redundant lifecycle logic in subclasses, then move the existing dependent PR stack toward merge without unrelated refactoring.

Status: owner-approved roadmap. Rejected large implementation rolled back. Step 1 candidate measured together with Project consumer before publication. Iteration base: 6c74828f8b496f750b7e2a79795abe3fb5f4d22b.

1. [ ] Core: implement the accepted Lifecycle predicates, repeated-start and stop semantics, and the approved Container specialization in PR #98. Update native acceptance tests and lifecycle contracts; verify Core tests, address reviews, and make PR #98 merge-ready.
2. [ ] Consumers: migrate affected subclass uses of _running, remove only duplicate generic start/stop behavior, preserve Petal release/publication and native Container identity. Integrate the approved PersistentLifecycle consumer changes; verify affected tests and review the minimal production diffs.
3. [ ] Platform: resolve the existing PR #17 base conflict, update dependent #18 and #19 in stack order; preserve approved public Discovery readiness, ingress independence, authorization and existing project operations. Identify any unresolved contract that blocks safe implementation rather than silently relaxing it. Verify each PR and merge in dependency order when ready.

No public deployment, unrelated experimental PR, or unapproved API is included. Core and consumer native checks passed; Platform runtime and merge gates remain open.

## Verification at resumed checkpoint

- Core #98 at e12b93d: native Python 51915622581 and Docker 51915622573 passed. All consumer PRs have green native checks: Bus #21 (51914341150), App #39 (51915560314), HTTP #21 (51914349939), MCP #26 (51914791227), Project #35 (51914380545). Consumer checks pin the earlier matching Lifecycle source; the last Core changes affect native Container only.
- Platform #17 entrypoint merge conflict resolved; native service 51915249982 passed. #18 service 51916399672 and #19 service 51916412902 passed. #18 real runtime 51916399668 fails before tests at docker info; #19 runtime cancelled by newer documentation revision. Docker daemon availability is required for real runtime verification. No merges performed.
- Current candidate retains the existing two-phase create/start vocabulary but moves Traefik desired-config preparation to inherited create; this exact caller-facing specialization must be checked against the accepted Traefik start intent before merge. No new public deployment or credential behavior authorized. Remaining blockers: real Platform runtime checks, exact production-delta minimization, pre-merge review choice and contract validation.
