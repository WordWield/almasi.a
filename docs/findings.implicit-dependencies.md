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
