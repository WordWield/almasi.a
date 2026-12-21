# Rollback decisions

Objective: automatic rollback of an admitted synchronous native Python callable region, with no manually registered inverse actions. The owner requested a Core PR containing Compiler and Rollback on 2026-12-21.

## Accepted decisions

- Public entry points: `a.rollback` and `a.exceptions.RollbackImpossible`. Normal return retains effects; failure restores controlled state and propagates the original exception, within the agreed admitted domain. Unsupported effects must be refused before body effects.
- Exception placement (2026-12-21): the owner explicitly revised the previously approved root exception name to `a.exceptions.RollbackImpossible`, following the existing `root/exceptions/` namespace. No root alias is required. The exception belongs in `root/exceptions/rollback_impossible.py`.
- Question 1 (2026-12-21): two-stage admission. At decoration, check the statically ascertainable implementation. At each invocation, before the first body effect, validate actual arguments, bindings, the reached control path and the restoration prerequisites. No new reversibility discovery during recovery. The restoration plan must be prepared before body execution. This is a contract for admitted isolated state, not a guarantee against arbitrary environmental or interpreter failures.

- Core PR direction (2026-12-21): introduce the shared `a.Compiler.get_dependencies(code, offsets=None)` and `a.rollback` using it; keep Code-specific geometry and normalization outside Core. Benchmark the candidate. The current bounded prototype is the review baseline, not approval of additional effects or universal rollback.

## Pending decisions

Question 2: rollback trigger conditions. Question 3: nested rollback semantics. Question 4: admitted state/effects. Question 5: isolation contract. Concrete entities and the exact shared analyzer API remain proposals until explicitly approved.
