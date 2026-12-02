# Reflection signatures

Reflection classes own independent `__signatures__` dictionaries, initialized
before subclass hooks execute. `__get_method_signature__(name)` lazily stores
the resolved signature by method name and returns the same dictionary on
subsequent calls. A caller must treat the returned contract as read-only;
Strict prepares the contract during class creation. Inherited signatures
are resolved in the defining class's namespace.

Successful Reloadable class replacement clears the old and new class
caches and the caches of rebased descendants, including indirect descendants.
Failed replacement does not clear them. Strict's prepared method metadata
remains attached to the wrapped method so it can be recovered after a cache
clear without discarding its type contract. Arbitrary monkey-patching outside
the reload lifecycle is not a supported cache invalidation operation.
