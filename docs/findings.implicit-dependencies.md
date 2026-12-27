# Implicit Dependencies: findings

- Existing `lib/imports.py` assigns module metadata and fork-specific `__builtins__` on both initial load and staged reload.
- Existing `main.py` `A.fork()` uses a plain builtins dictionary with a fork-aware `__import__`; fork-local library identity must survive any proposed implicit binding.
- Existing Loader `_Libraries.imp()` owns acquisition and `sys.modules` identity; `_prepare()` can pull/clone and install requirements. A syntactically valid identifier alone is not evidence of an authorized library dependency.
- `future.no_imports.md` records proof of concept, not an approved production contract. No production change authorized.

## Experiment: CPython 3.13.5 (local container, 2026-12-27)

Seven repeats of 500,000 function calls, 50,000 warmup calls; median ns/call, including function invocation. The library face was an in-memory SimpleNamespace and the package was a synthetic ModuleType; no network, installation, native Almasi integration, or shared-runner CI was involved. Values are illustrative local measurements, not cross-version guarantees.

| Variant | len(()) | facebook | facebook.Controller |
| --- | ---: | ---: | ---: |
| Exact dict, global binding | 27.18 | 23.31 | 35.39 |
| Exact dict, builtins binding | 26.43 | 22.84 | 35.98 |
| Builtins subclass, __missing__ without cache | 49.59 | 159.78 | 181.45 |
| Builtins subclass, cache on first miss into globals | 49.65 | 23.03 | 34.87 |
| Globals subclass | 295.94 | 157.38 | 169.61 |

- dis(adaptive=True) confirmed LOAD_GLOBAL_BUILTIN for ordinary builtin lookups with exact dicts, LOAD_GLOBAL_MODULE for prebound globals and cached dependencies, and generic LOAD_GLOBAL for builtin lookups with a subclass. The cache-global prototype called its missing hook only once, but builtin slowdown remained. Replacing module.__dict__['__builtins__'] after creating a function did not replace that function's existing builtins mapping.
- Synthetic package-qualified lookup almasi.facebook.Controller: 309.75 ns/call with repeated module __getattr__, 50.08 ns/call after publishing the actual face as a module attribute (one miss). Direct facebook.Controller was 35.39 ns/call. These are not measurements of the real Loader, which also performs name validation and locking. A package attribute publication optimization would need to preserve sys.modules identity and invalidation; do not implement a second cache.
- symtable identifies a referenced global in a nested function; eager binding of all such references would nevertheless acquire facebook even if the conditional branch is never reached. It also needs scope and dynamic-binding semantics, including conditional imports, global assignments, exec and shadowing. Static discovery alone does not preserve first-use semantics.
- Missing unknown identifier produced NameError; a deliberately recognized failing dependency propagated ImportError. Retain that distinction.

## Architectural conclusion (proposal, not accepted decision)

Keep exact dicts and existing Imports as the module execution owner; existing __lib__ already expresses the effective source/fork context. Existing fork metadata and import redirection establish which own/inherited library names must resolve to the fork. If convenient implicit names are approved, bind only deterministically known faces (actual objects, not proxies) into module globals before initial execution and staged reload. Preserve explicit Python shadowing and do not inject arbitrary globally loaded modules. Do not assume canonical almasi.<name> resolves a fork-local library: existing fork import redirection applies to imports, not arbitrary attribute access on the canonical package. For external libraries, the existing qualified package namespace is the native truly lazy path; direct explicit bindings remain the hot-path baseline. An optional injected canonical namespace name is a separate notation proposal, requiring collision and fork semantics to be defined. Static prebinding of trusted external names is a distinct, eager-at-component-load alternative; do not confuse it with runtime first-use laziness. No new loader, proxy, registry, source/bytecode transformation, or generic __missing__ hook recommended. Arbitrary unknown names must not trigger unrestricted acquisition.

Python's native explicit lazy imports (PEP 810, target Python 3.15) are a future candidate when supported versions change; compatibility with Almasi publication and fork behavior is unverified. CPython 3.11/3.14/3.15 and actual fork/reload integration were not tested in this container. Source: https://docs.python.org/3.13/reference/executionmodel.html ; https://peps.python.org/pep-0810/ . No production code changes.

## PEP 810 follow-up (2026-12-27)

Source review: [PEP 810](https://peps.python.org/pep-0810/), [Python 3.15 language reference](https://docs.python.org/3.15/reference/simple_stmts.html#lazy-imports), [types.LazyImportType](https://docs.python.org/3.15/library/types.html#types.LazyImportType). PEP is Final and targets Python 3.15. Its native global bindings reify on use and specialize to ordinary global lookup after resolution. It does not resolve arbitrary unbound names. LazyImportType has no public constructor; avoid relying on undocumented direct invocation of __lazy_import__ or private C APIs.

- Proposed explicit notation: `lazy from almasi import facebook`. At reification Python uses the ordinary import protocol, so the existing package __getattr__ -> _Libraries.imp() path should remain sufficient. No Loader changes are justified in advance. Prefer from-import rather than assuming import almasi.facebook already has a native finder for absent checkouts.
- Existing fork Imports supplies an exact builtins dict with fork._fork_import as __import__. PEP 810 resolves via __import__ at reification. Compatibility is plausible, not tested; verify identity for own/inherited names, unrelated canonical libraries, initial load and staged reload, and that introspection via globals or __dict__ does not leak unresolved proxies into class/state copying. The original fork implementation may itself eagerly touch canonical names within _fork_import; do not change this contract speculatively.
- Transitional public syntax: module-level __lazy_modules__ = {'almasi'} followed by normal from-import; on older versions imports remain eager. This setting applies to the imported module rather than individual from-list members. Use explicit opt-in and preserve eager bootstrap, side-effect ordering and application lifecycle; avoid globally enabling lazy imports. Deferral can move acquisition, package installation or failure into a serving request; select only dependencies whose acquisition may genuinely be deferred.
- For future implicit bindings without user-written import statements, an experimental alternative is executing a generated native lazy from-import statement in the actual component globals for deterministically known authorized names before initial load and reload; no proxy registry or dictionary subclass. That is an explicit binding creation mechanism, not unknown-name discovery. It adds complexity and is not recommended until a necessary case is demonstrated. Already-known faces may simply be bound directly. Python's supported syntax should precede any such experiment.
- Runtime verification unavailable: local environment has CPython 3.13.5 only; uv lookup found no 3.15 and an isolated download attempt failed with DNS resolution error. No 3.15 compatibility or speed measurement is claimed. The remaining native proof requires an available 3.15 interpreter and actual Almasi integration: unused dependency not acquired; first use uses Loader once; fork identity correct; reload and failure propagation; warmed lookup and builtin baseline; older-version transitional behavior. No production changes or new CI requests.

## Self-hosted native experiment, Python 3.15.3 (2026-12-27)

Draft [PR #102](https://github.com/WordWield/almasi.a/pull/102) contains only an experimental workflow; Core and Loader production sources were unchanged. Loader pinned to 0a0c537310a541899a0fb17a18bffb849b746c9f. First run 52176085399 failed in setup-python because the self-hosted macOS account could not create /Users/runner. uv provisioned Python 3.15.3 under the job-owned temporary directory for both subsequent runs. All three cleanup steps succeeded.

[Run 52176211696](https://github.com/WordWield/almasi.a/actions/runs/52176211696) (head dc12264173efa097371886c1d806cbcb619f2f11): seven alternating pairs of 500,000 calls after 50,000 warmup calls, median ns/call. Standard-library math binding, exact globals/builtins dicts; not a whole-application benchmark.

| Operation | Eager ns | Lazy resolved ns | Median paired delta |
| --- | ---: | ---: | ---: |
| Global binding | 13.6443 | 13.5998 | +0.20% |
| len(()) | 18.1847 | 18.3947 | +1.19% |

Identical specialized instructions: LOAD_GLOBAL_MODULE for global and LOAD_GLOBAL_BUILTIN for len, in both variants. No meaningful persistent lookup penalty detected in this benchmark. First-use latency not measured. The integration log was internally inconsistent about its failed assertion, so fork/reload was independently disambiguated without rerunning the benchmark.

[Run 52176395271](https://github.com/WordWield/almasi.a/actions/runs/52176395271) (head 783cd166d3b81c9c37f5ec7d9517772a973a0874) used native Tester and real Core/Loader with disposable local fixture libraries. Unused external and broken dependencies not loaded; first access acquired external exactly once; canonical and both fork identities correct for own/inherited libraries; unrelated library shared; class identities separate; intentional RuntimeError propagated and failed library not left in sys.modules. Native reload replaced the class while retaining the instance, updated only Alice's version and preserved unrelated external dependency identity. HOWEVER reload_child and reload_parent were both false: lazy own/inherited bindings no longer resolved to Alice after reload. All other reported checks true. Final test intentionally remained failing on these two violated invariants. This disproves full drop-in PEP 810 compatibility in the current Core. Exact root cause remains unverified. Inspect staged module execution and deferred reification context in a future isolated experiment; do not modify production or assume canonical fallback without evidence. No CI matrix, system Python, or production ontology was changed. Earlier interpreter-unavailable finding is superseded by these actual native results.
