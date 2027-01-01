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

## Accepted refinements (2026-12-25)

- Rename the existing `_running` readiness predicate to `_is_running` across its applicable definitions and uses, without introducing another state or a compatibility alias. No public `is_running()` contract has been approved.
- Repeated `start()` while the component is running MUST ignore newly supplied startup arguments, preserve the active configuration, and return the existing Lifetime Future. Configuration changes are a separate intent. This removes the earlier unchanged-argument restriction for an already running component.
- Accepted: `_is_running` is cleared as the final step of stopping, after successful release, not at the beginning of cleanup. A repeated `start()` during the stopping of a running component does not change anything or schedule a restart; it returns the existing Lifetime Future. Preserve failure propagation and do not treat unfinished or failed release as successful termination.
- Accepted: if `_is_running` or `_is_starting` is true, a repeated `start()` is ignored. Do not execute startup again or apply new arguments. Return the existing Lifetime Future; the original start caller retains its readiness wait. Do not add a readiness wait merely for the ignored repeated call.

- Accepted: add `_is_starting` to base Lifecycle, not to its individual subclasses. It identifies startup in progress. The predicate is set before starting and cleared when startup completes or fails; preserve error propagation. No production implementation authorized yet.

- Accepted: `stop()` during initial startup cancels that same lifetime and awaits actual release of resources, including partially acquired resources. It must not start another lifetime or permit destruction before successful release. Preserve the original startup caller's cancellation/failure outcome.

## Update and stop ordering (2026-12-29)

- Accepted by the owner: `stop()` waits for an active `update()` to complete before releasing the component. Do not cancel an admitted update merely because stop was requested.
- Reuse existing Lifecycle synchronization; do not introduce additional state or locks for this purpose. Preserve the accepted start/stop idempotence and lifetime guarantees.
- The exact update API and production implementation remain proposals; this decision does not authorize code changes.

## Accepted update contract (2026-12-29)

- `await update(*args, **kwargs)` applies a domain change and returns the result of `__update__`; only an active lifetime admits updates. A missing hook raises NotImplementedError. An inactive lifetime raises RuntimeError.
- Reuse a single internal `_cascade` for update and existing register/unregister execution routing, preserving results, Thread affinity and cancellation drainage. No automatic traversal; the domain owner explicitly awaits its children.
- Serialize updates with the existing admission lock, retain the protected release path `_release_lifetime`, and keep `stop()` unchanged. Preserve immediate repeated start and actual retirement. No new runtime state, locks, threads, or Thread/Future APIs.
- An update must not recursively update or stop itself or an ancestor whose completion depends on that update. Preserve the established ownership direction.
- Owner approved the proposed contract; implementation is subject to approval of the Roadmap and native regression/competitive-operation tests.

## Accepted refinements (2026-12-29)

- All concurrent `start()` callers await the same readiness and receive the same Lifetime Future. New startup arguments are ignored during an admitted lifetime. This supersedes the original-caller-only readiness rule above.
- Observer cancellation never cancels the admitted lifetime. Explicit stop or Lifetime Future cancellation owns termination. Remove `__cancel_start_on_error__` from the base and subclasses; no optional policy. Composition rollback retains explicit stop. Keep PersistentLifecycle unchanged.

## Parent ownership (2026-12-31)

- Owner approved `Lifecycle.__parent__`, assigned directly by Lifecycle registration before child acquisition. Root and unregistered components default to None. Consumers do not assign it.
- Stop retains the composition and parent. Unregister and replacement clear the retired child's parent after cleanup. Reuse existing registration/retirement and rollback, without new cycle detection, phases, locks or a separate parent rollback mechanism.
- Remove redundant Protocol.transport ownership and constructor arguments in dependent PRs; preserve independent protocols and lifecycle ordering. App resolves external_url once at startup and cascades local string adjustments using Protocol → Petal. No extra Bus calls. The App URL decision is maintained in the App repository.

## Exclusive registration (2026-12-31)

- Owner approved registration as the sole way to establish Lifecycle ownership, including before startup. Initialize empty child mappings; remove the redundant identity scan from child admission. Same-name republication remains valid; a different name or owner cannot register an already owned child. No additional mechanism.
