# Lifecycle parent findings

- Lifecycle is the owner of registration, acquisition and retirement (`lib/lifecycle.py`). The existing retirement path can release parent references without a separate rollback mechanism.
- Core has existing direct predeclared mappings in some tests. Those do not pass through register; `__parent__` identity is guaranteed through registration only. Existing acquisition/rollback behavior is retained.
- App Protocol's transport attribute duplicates lifecycle ownership. The transport must be registered before any dynamically started protocol needs its App ancestor. Existing Project/Petal cross-process ownership remains separate.
- The existing Core workflow runs automatically when a code-changing PR is opened; no workflow modifications or extra manual test dispatches.

- Core #112 merged after native Python 3.11, 3.13 and container CI. Transport is assigned before protocol acquisition by the existing Lifecycle register operation. Existing App transport/protocol acquisition order does not need another phase.
- Bus, Socket and Docker production protocols inherit the constructor change; their standalone tests must register a protocol with its physical owner before using `__parent__`. Project and Platform production callers use the same native owner reference. All dependent PRs pin matching source commits, without introducing a separate dependency mechanism.

## Second ownership audit

- Core `__set_child__` still scans all values for duplicate object identity. This duplicates `__parent__` only when every child is registered natively, including before startup. `root/tests/test_lifecycle.py` still declares nonempty child mappings directly (lines 499 and 753 at d2dcf5a); the documented stopped-mapping contract permits this. Removing that scan requires migrating declarations and explicitly narrowing the contract; no production change made. Parent identity does not replace readiness, lifetime observation, retirement or same-name replacement checks.
- App `__stop__` stops children and then discards `transports` directly. A retained Transport reference can still point to App after that owner discards its composition. Review using existing unregister when withdrawing declarations; do not introduce a separate cleanup mechanism or change stop retention globally.
- HTTP Discovery is a Module, not a registered Lifecycle child. Its `_protocol` reference is not duplicate Lifecycle ownership. Proxy's `_remote` and Hyperproxy's same-upstream comparison describe remote identity, not local ownership. Project's Petals and Petal's Process use separate domain lifecycle operations; converting them to mandatory Lifecycle children would change independent start/stop semantics. No conversion proposed.
- Uvicorn.url is explicit listener admission configuration; App.external_url can be Bus-resolved. Uvicorn._dispatch uses the former for owner admission and MCP SDK uses it for allowed hosts/origins. Replacing it with App.external_url through the parent chain is not a semantics-preserving simplification. Keep standalone transport support and preserve the approved one-time App URL resolution and local protocol-first cascade.
- Audit inspected Core, App, HTTP, MCP, Bus, Socket, Docker, Project, Platform and selected Auth/Face services. GitHub code search returned no matches despite known source occurrences; exhaustive organization-wide coverage is not established. No additional production changes or tests in this audit.

## Approved exclusive registration

- Core admission now checks the existing entry and `__parent__` in O(1); direct nonempty test declarations migrated to native registration. Existing same-name publication, retirement and release behavior retained. App's known direct test declarations require migration when its CI adopts the new contract.
- App can detach transports by scheduling inherited `unregister` in its existing AsyncExitStack before scheduling `__stop_children__` (LIFO). This retains reverse-order stopping, early Bus cleanup and the distinction between withdrawing a declaration and successfully releasing resources. The existing App finally discards all transport declarations even on failed shutdown; detachment in stack cleanup preserves that policy but must not be described as confirming successful release. Proposed only; no App changes in this iteration.
