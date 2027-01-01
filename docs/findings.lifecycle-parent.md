# Lifecycle parent findings

- Lifecycle is the owner of registration, acquisition and retirement (`lib/lifecycle.py`). The existing retirement path can release parent references without a separate rollback mechanism.
- Core has existing direct predeclared mappings in some tests. Those do not pass through register; `__parent__` identity is guaranteed through registration only. Existing acquisition/rollback behavior is retained.
- App Protocol's transport attribute duplicates lifecycle ownership. The transport must be registered before any dynamically started protocol needs its App ancestor. Existing Project/Petal cross-process ownership remains separate.
- The existing Core workflow runs automatically when a code-changing PR is opened; no workflow modifications or extra manual test dispatches.

- Core #112 merged after native Python 3.11, 3.13 and container CI. Transport is assigned before protocol acquisition by the existing Lifecycle register operation. Existing App transport/protocol acquisition order does not need another phase.
- Bus, Socket and Docker production protocols inherit the constructor change; their standalone tests must register a protocol with its physical owner before using `__parent__`. Project and Platform production callers use the same native owner reference. All dependent PRs pin matching source commits, without introducing a separate dependency mechanism.
