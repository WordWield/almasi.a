# Implicit Dependencies: research progress

Objective: compare minimal approaches using existing Imports, fork and Loader, without production changes. Determine whether a design can preserve native lookup performance, identity and error behavior.

## Roadmap

- [x] Verify source contracts and compare name-resolution variants on available CPython; report measured tradeoffs, remaining conditions and minimal architectural recommendation.

- [x] PEP 810 source and architecture assessment (added at owner request, to evaluate native lazy imports and preserve Loader/fork contracts).
- [ ] Native Python 3.15 compatibility and performance proof; blocked by unavailable interpreter and failed DNS download in the current environment. No production work authorized.

Completed research: local CPython 3.13.5 experiments confirmed exact-dict native lookup specialization and measured the builtins-subclass penalty. The minimal candidate is deterministic binding of existing faces in Imports, retaining the existing qualified Loader path for truly lazy external dependencies. No claim of zero overhead for repeated qualified lookups, no full native integration or other interpreter verification. See findings. Production code unchanged; no implementation approved.

PEP 810 assessment completed. The smallest candidate is explicit native lazy from-import through the existing Loader and fork hook, subject to runtime verification. No 3.15 runtime was available; see findings.
