# Lifecycle decisions

## Mandatory universal idempotence of start and stop

**Owner decision, 2026-12-25: "start and stop MUST be idempotent in all base and subclasses".**

This is a binding architectural invariant, not an optional policy, a Container-specific exception, or an implementation preference.

- Every Almasi lifecycle base and every specialization MUST honor idempotent start and stop.
- Repeating start for the same already-running component and unchanged intent MUST NOT create another execution, reacquire resources, start children again, or raise merely because the component is already running.
- Repeating stop for an already-stopped component MUST NOT repeat release side effects or raise merely because it is stopped.
- Idempotence MUST NOT hide real acquisition or release failures, imply readiness before readiness is established, or weaken native resource ownership and actual termination guarantees.
- Centralize the common guarantee at Lifecycle and reuse it throughout inheritance. Do not require each subclass to implement its own generic idempotence mechanism.
- Subclasses remain responsible for their domain-specific resource contracts. Preserve PersistentLifecycle's separate creation and destruction operations.

This decision supersedes the repeated-start rejection in the current architecture.lifecycle.md and the earlier proposal to introduce idempotence only in Container. The existing source does not yet implement this new invariant. Audit all relevant lifecycle bases, overrides and consumers. The exact contracts for concurrent calls during transitions, changed startup arguments, failed release, and native generation replacement must be established before implementation; do not silently select them.

No production implementation or merge is authorized by this decision record alone.
