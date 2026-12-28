# Implicit Dependencies: research progress

Objective: compare minimal approaches using existing Imports, fork and Loader, without production changes. Determine whether a design can preserve native lookup performance, identity and error behavior.

## Roadmap

- [x] Verify source contracts and compare name-resolution variants on available CPython; report measured tradeoffs, remaining conditions and minimal architectural recommendation.

- [x] PEP 810 source and architecture assessment (added at owner request, to evaluate native lazy imports and preserve Loader/fork contracts).
- [x] Native Python 3.15 compatibility and performance assessment completed; measured native performance and established a reproducible reload identity counterexample. Full compatibility disproved; no production work authorized.

- [x] Isolate the reload identity failure and verify the smallest native solution (added at owner request); verified with run 52179154726. No production changes.

- [x] Explore non-3.15 alternatives for no imports and native lookup speed (added at owner request); local symbol-table and first-miss experiments complete, see findings.

- [x] Compare native compiler symbol discovery and verify repository-driven binding on Python 3.11/3.13, including real Loader acquisition and fork/reload; passed run 52187894808. No production changes or catalog.

- [x] Investigate elimination of custom opcode analysis while retaining native pyc and fork semantics; verified co_names ambiguity, native checked-hash behavior and compilation-hook cache collision locally.

- [x] Investigate simpler native alternatives with unchanged timestamp pyc policy; tested inspect.getclosurevars, modulefinder inspection, native cache collision and unsafe NameError retry.

- [x] Minimize selected-code name extraction through native dis and present a proposed diff preserving existing cache policy; compared two grouping approaches locally, verified timestamp collision selection and recorded static limitations.

Completed research: local CPython 3.13.5 experiments confirmed exact-dict native lookup specialization and measured the builtins-subclass penalty. The minimal candidate is deterministic binding of existing faces in Imports, retaining the existing qualified Loader path for truly lazy external dependencies. No claim of zero overhead for repeated qualified lookups, no full native integration or other interpreter verification. See findings. Production code unchanged; no implementation approved.

PEP 810 assessment completed. The smallest candidate is explicit native lazy from-import through the existing Loader and fork hook, subject to runtime verification. No 3.15 runtime was available; see findings.

Owner authorized a dedicated self-hosted run. Draft [PR #102](https://github.com/WordWield/almasi.a/pull/102) contains only .github/workflows/pep810-experiment.yml; do not merge. [Run 52176085399](https://github.com/WordWield/almasi.a/actions/runs/52176085399) was launched. Tested Core production source is the master revision at 58222ecbf732cf96994bb46c0364526b750266e6; Loader 0a0c537310a541899a0fb17a18bffb849b746c9f. Native Tester uses isolated local fixture libraries and measures warmed lookups. Await actual run result and cleanup proof before closing step.

Run 52176085399 failed before tests: setup-python downloaded CPython 3.15.3 but its install script attempted mkdir /Users/runner (permission denied). Cleanup verified. Replaced setup-python with uv-managed interpreter inside the job-owned temporary directory, without sudo or host-wide installation. Retry [52176211696](https://github.com/WordWield/almasi.a/actions/runs/52176211696), head dc12264173efa097371886c1d806cbcb619f2f11, was executed. No production changes.

Final result: CPython 3.15.3 ran successfully in the isolated uv environment. Benchmark and initial Loader/fork/failure checks passed. Diagnostic run 52176395271 proved loss of fork-local child and parent identity after actual reload, while class replacement and version isolation succeeded. Cleanup succeeded in every run. Findings updated with measurements and evidence; research step complete with negative compatibility result. Draft PR #102 remains unmerged; production delta 0. A separate root-cause investigation would be needed before adoption.

Reload follow-up: CPython v3.15.3 Objects/lazyimportobject.c _PyEval_LazyImportFrom can reuse an already-published package attribute without calling custom __import__; this is a hypothesis for the observed failure, to test against actual fork globals and a controlled package publication. Compare explicit eager imports for already-present own/inherited library faces with native lazy imports for independent external dependencies.

Root-cause assessment complete: run 52179154726 reproduced the reload mismatch, isolated CPython's cached package attribute shortcut independently of reload, and passed the mixed eager-own/inherited plus lazy-external fixture through actual reload. Cleanup successful. No production changes, no merge. Findings records the usage limitation and evidence.

Latest direction: retain Python 3.11–3.13. Prefer actual ordinary global bindings at component load, using known library identity and optional compiler symbol discovery for authorized external dependencies. Local synthetic benchmark supports native hot-path lookup; eager component-load cost and discovery limitations remain. No production code changes or new CI requested.

Latest owner constraints: repositories are the sole authority for names, Loader is the sole acquisition path. Compare symtable vs compiled name discovery; test only in disposable Core copies using local Git fixture repositories and existing Loader. No remote catalog or private Loader API.

Repository-driven assessment complete: symtable preferred in local comparison. First runner attempt 52187827423 failed due to untracked empty root directory in fixture; corrected without touching production. Final run 52187894808 passed both Python 3.11.14 and 3.13.18, real Git clone through Loader, fork identity, explicit reload, missing Git failure and native performance. Cleanup verified. Python 3.12 and general dynamic Python semantics not tested. No production changes. Findings includes details and remaining contract questions.

Further minimization: keep native symtable and ordinary globals; checked-hash pyc is a possible native cache policy if separately approved, with stable-source constraint. No solution found that both guarantees exact source/code agreement under timestamp collisions and preserves unchanged timestamp cache policy without inspecting selected bytecode or changing notation. Production unchanged; no new CI requested.

Owner rejected checked-hash policy. New counterexamples rule out inspect.getclosurevars, modulefinder and execution retries as general replacements. Preserve native timestamp policy; exact selected-code dependency discovery still needs limited native dis classification or an explicitly narrowed contract. No production changes.

Latest proposal: native dis static binding using one disassembly per nested code object and existing Loader, +31 hypothetical production lines against current Imports, no code changed. Tuple-based extraction preferred over additional grouping. Static binding semantics still need owner decision and full integration proof before implementation.
