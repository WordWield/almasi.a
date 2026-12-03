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

## Method classification

`__is_method__(name)`, `__is_public_method__(name)` and
`__is_private_method__(name)` accept a string attribute name on a Reflection
class or instance and return bool. A method is an ordinary function or a
function-backed classmethod or staticmethod. A leading underscore denotes
private (including framework methods); other method names are public.
Missing names and non-method attributes return False. Classification never
binds or invokes descriptors and does not require evaluable annotations.
An existing signature cache entry proves method membership without further
reflection. On a cache miss, static attribute lookup is used; classification
alone does not compute a signature. Every signature contains the mandatory `declaration` string: `instancemethod`,
`classmethod` or `staticmethod`, alongside `inputs` and `output`. This
describes the receiver binding contract, not the Python function or descriptor.
`__get_method__(name, **attributes)` resolves and binds the actual public
method without requiring annotation resolution. Strict preserves the declaration
category when wrapping a method.

Every signature also contains `is_async` (bool), determined from the underlying
function, including classmethod and staticmethod descriptors. Strict uses this
field to preserve coroutine invocation when decorating methods.

Strict's symmetric conversion and failure contract is documented in [architecture.strict.md](architecture.strict.md).
