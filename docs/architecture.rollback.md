# Compiler and automatic rollback (review contract)

## Compiler

`a.Compiler.get_dependencies(code, offsets=None)` is a class method taking
a native CPython 3.11 code object from the ordinary Python compiler.
`offsets` is an optional nonempty set of native instruction offsets; None
selects the whole owner. A selected region must have a unique supported
entry/exit and a bounded acyclic dependency traversal. Exception-table
regions, unknown instructions and invalid offsets are refused. The analyzer
does not execute the function, its calls, descriptors or predicates.
Do not supply hand-crafted bytecode or non-native constant objects.

The return value is (paths, roots). Paths are sorted tuples of
('path', ('guards', ...), ('effects', ...), terminal). Each guard is
('true' or 'false', term); each effect is a symbolic operation with its
operands. The terminal is ('return', term), ('raise', term), or
('region-exit', ... local bindings). Roots maps native bytecode offsets
to sets of symbolic terms. Constants are (('constant', index),), where
index identifies the actual co_consts slot; an implicit None comparison
uses (('constant', None),). Inputs are ('input:N',), globals ('global:name',),
and writes ('store-attribute:name', receiver, value). Attribute terms,
calls, operators, closure reads and truth effects retain their operand
relations. Unsupported instructions or cyclic/budget-exceeding paths raise
AssertionError; unsupported interpreter, empty or invalid owner raises
ValueError; unknown offsets raise KeyError. No blanket Python semantic
coverage is implied.

```python
from almasi import a

def update(obj, value):
	obj.value = value

paths, roots = a.Compiler.get_dependencies(update.__code__)
```

## Rollback

```python
from almasi import a

@a.rollback
def update(obj, value, error):
	obj.value = value
	if error:
		obj.value = None

update(obj, 42, False)
```

The bare decorator accepts an ordinary synchronous Python function.
Static admission occurs at decoration. Each invocation validates the
actual code identity, arguments, selected Boolean path, ordinary native
function/method bindings, storage and value lifetime before running the
original function. On normal completion all writes remain. On a
BaseException escaping the body, the prepared journal restores previous
attribute presence and object identity, then the original exception is
reraised. Explicit raise of an already constructed exception instance is
admitted; constructing an arbitrary exception through a call is not.
An unsupported operation is refused with
`a.exceptions.RollbackImpossible` before body effects.

The initial domain is the existing bounded prototype: CPython 3.11,
ordinary isolated Python instance dictionaries, native scalar/object values
and recursively checked plain dictionaries, stable function/global/class
bindings, direct acyclic calls, and Boolean input guards. The caller must
exclude concurrent/reentrant mutation, external observation, custom C
storage, asynchronous interruption of recovery, and custom lifetime
effects. Arbitrary descriptors, container mutations, I/O, opaque calls,
decorated callees, generators, async functions, loops, custom truth
protocols and process crashes are not supported. Nested ordinary native
calls share one journal. Nested independently decorated functions are not
admitted. No general transaction or universal reversibility claim.

The native wrapper closure is the same required function-binding pattern
as Core Strict. The code uses a single invocation-local dictionary for
before-images; the static top-level paths are retained by the wrapper.
No shared mutable cache or dependency on Almasi Code is introduced.
A full positional call binds directly from native parameter slots; all
other calls use the existing signature binding and current defaults.
Each invocation validates a receiver's native storage once per selected
path, while checking every target declaration separately. Storage facts
are never reused across separate invocations.

Performance is measured by the existing native Tester: median of five
2,000-call samples for one write, four native Container writes, and a
native exception, relative to the same undecorated function. Results are
printed as ROLLBACK_BENCH lines.
