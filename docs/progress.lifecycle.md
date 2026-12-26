# Lifecycle convergence roadmap

Objective: implement the agreed universal idempotence in Lifecycle and remove redundant lifecycle logic in subclasses, then move the existing dependent PR stack toward merge without unrelated refactoring.

Status: owner-approved roadmap. Rejected large implementation rolled back. Step 1 candidate measured together with Project consumer before publication. Iteration base: 6c74828f8b496f750b7e2a79795abe3fb5f4d22b.

1. [ ] Core: implement the accepted Lifecycle predicates, repeated-start and stop semantics, and the approved Container specialization in PR #98. Update native acceptance tests and lifecycle contracts; verify Core tests, address reviews, and make PR #98 merge-ready.
2. [ ] Consumers: migrate affected subclass uses of _running, remove only duplicate generic start/stop behavior, preserve Petal release/publication and native Container identity. Integrate the approved PersistentLifecycle consumer changes; verify affected tests and review the minimal production diffs.
3. [ ] Platform: resolve the existing PR #17 base conflict, update dependent #18 and #19 in stack order; preserve approved public Discovery readiness, ingress independence, authorization and existing project operations. Identify any unresolved contract that blocks safe implementation rather than silently relaxing it. Verify each PR and merge in dependency order when ready.

No public deployment, unrelated experimental PR, or unapproved API is included. CI completion is not yet claimed.
