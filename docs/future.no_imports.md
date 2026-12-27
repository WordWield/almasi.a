# Future: No Imports

## The discovery

**What if the mere use of a name were sufficient to bring a library into existence for an application?**

Imagine writing an Almasi controller that inherits from `Facebook` without first importing Facebook, declaring its library as a dependency, or loading any social transport that the application does not use.

The remarkable discovery is that Python already gives us the missing piece: **`dict.__missing__`**. It is not a hook invented by Almasi. It is a standard Python mapping protocol which, in the tested CPython implementation, can also participate in resolving otherwise unknown names through a custom `__builtins__` mapping.

Almasi can become even lazier: the need for a dependency is expressed by using it. Nothing needs to be loaded merely in anticipation of that need.

## Intent

Eliminate redundant explicit imports in Almasi-managed application code wherever a name can be resolved unambiguously from the existing namespace and trusted library sources.

For example, the intended future notation could be:

```python
class Avatar(Facebook):
    ...
```

Here `Facebook` need not have been imported, installed, or even known to the loader beforehand as an already loaded object. The name itself expresses the need.

The loader would discover the corresponding library, acquire it if absent and authorized, load it using the existing Almasi mechanisms, and provide the intended class. Explicit imports need not disappear from Python's underlying implementation or from code outside Almasi's managed execution context.

## Owner constraints (2026-12-27)

- Preserve the existing supported Python versions; do not require Python 3.15.
- Preserve native Python .pyc compilation, validation, reading and publication, including the existing timestamp-based invalidation policy; do not adopt checked-hash pyc. Preserve existing shared fork compiled-code caching and fresh-source reload semantics. Reuse Python rather than implementing a parallel compiler, loader or bytecode cache. Minimize total architectural complexity, not just the line count.
- No explicit imports for implicitly resolved Almasi dependencies in managed component source, with native runtime lookup performance as the target.
- Loader is the sole owner of canonical library acquisition and provision. Every implicit canonical library dependency must ultimately resolve through the existing Loader, using its one configured library checkout root (production default: `~/almasi/libraries`). An absent authorized library is acquired by Loader into that root; an existing library is provided by Loader with its canonical identity. Core must not search alternative directories, maintain a separate catalog/cache of libraries, clone, install or load libraries independently. Isolated tests may use Loader's existing ALMASI_PATH override, not an additional search path.
- Repository existence in the configured trusted Git source is the sole source of truth for the available canonical library names. No precompiled list, allowlist of individual libraries, generated catalog, or discovery index. Derive the repository name directly from the library identifier using Loader's existing naming convention. Use the local checkout or published object through Loader when present; otherwise Loader attempts acquisition from the configured Git source. Do not enumerate the organization or scan the library directory to decide whether a library name is valid. Preserve actionable errors for failed acquisition; distinguish definite absence from transport, access, dependency and execution failures. The precise identifier-selection and error contracts remain to be established.
- Preserve existing fork-local identity semantics: a fork changes the runtime binding of an already acquired library, not the source of its canonical library. Preserve ordinary Python bindings and explicit imports outside the managed implicit-dependency scope.
- The initial __missing__ discovery is experimental evidence, not a required implementation mechanism. The rule that maps otherwise unbound identifiers to authorized canonical library names, and the precise load-time versus first-use behavior, remain to be established. See [findings](findings.implicit-dependencies.md).

## The native Python mechanism

Python searches the applicable lexical and module namespaces before consulting built-in names. For a module executed by Almasi, a custom dictionary can be supplied as its `__builtins__` entry before execution. A dictionary subclass implements `__missing__(self, name)`; ordinary built-ins remain available in that dictionary.

On the tested CPython version, an otherwise unresolved name reaches this method. The method can return the resolved object. If the name is genuinely unknown, raising `KeyError(name)` results in the ordinary Python `NameError` at the access site.

This is not a global Python hook, source transformation, bytecode rewriting, or a modification of the interpreter.

### Experimental evidence

Repeated on CPython 3.13.5 on 2026-12-25:

- Executed a module with a dictionary subclass containing the ordinary built-ins and a custom `__missing__`.
- Declared a class inheriting from an initially absent `Facebook` identifier. The hook received the name and supplied a class.
- Accessed the same name inside a function and verified object identity.
- Accessed unrecognized names at module and function scope. Both produced `NameError`.

The experiment used an in-memory stand-in class. It demonstrates the name-resolution mechanism, not actual library discovery, installation, or integration with the current Almasi loader. `__missing__` is a documented dictionary protocol; using a custom built-ins mapping for interpreter name resolution is a CPython-specific implementation behavior that must be verified across supported versions and execution contexts.

## Necessary symmetry

The same act of referring to a dependency should suffice whether it is already loaded, installed but not loaded, or absent and available from an authorized source.

Preserve normal Python name resolution. Use Almasi resolution only when ordinary lookup cannot satisfy a name. Reuse existing namespace resolution, module loading and caching rather than creating a second importer or parallel registry.

The relationship between a name and a library must be unambiguous. A naming convention and a trusted namespace may make a separately maintained list of every library unnecessary; that remains an open design question. Never infer permission to install arbitrary packages from an unknown identifier.

## Invariants and questions for future exploration

- Preserve lexical binding, existing globals, built-ins, module identity, and ordinary errors for genuinely unknown identifiers. Unbound local variables and attribute lookup are different from unresolved global names.
- Restrict automatic acquisition to authorized, trusted sources and dependencies. Unknown identifiers must never become unrestricted package-installation requests.
- Distinguish an unrecognized name from a recognized library whose loading or installation fails. Do not hide a real failure behind a `NameError`.
- Determine how naming conventions, discovery, conflicts, version constraints, installation permissions, concurrency and caching interact with the existing Core contracts.
- Determine how this fits the current module execution mechanism and the existing ideas in [future.python_file_resolution.md](future.python_file_resolution.md). Evaluate the existing acquisition facilities described in [pip.md](pip.md), without assuming that their present contracts authorize automatic installation.
- Verify supported CPython versions and execution contexts, including functions, class declarations, concurrent first access, errors, and compatibility with development tools.

## Status

Future architectural idea. The underlying CPython mechanism is experimentally verified; the production API, discovery policy and integration are not yet designed or approved.

**The joy of this discovery is that Python already had the door. Almasi only needs to discover what belongs on the other side.**
