# Strict

Strict executes typed Python methods using the declared types as their only
conversion contract. Import it as `a.base.Strict`:

```python
from almasi import a

class Counter(a.base.Strict):

	def add(self, value: int, offset: int = 1) -> int:
		return value + offset

assert Counter().add('41') == 42
```

## Application contract

- Every public method declared by a Strict subclass requires annotations for
  every input and the result. Private and framework methods are not wrapped.
  Inherited methods retain their checked contract.
- Native instance, class and static methods, synchronous and asynchronous
  calls, positional/keyword arguments, defaults and variadic arguments retain
  Python's binding semantics.
- Before the method body runs, Strict binds arguments and applies defaults.
  Each input is converted according to its annotation. An input with a
  declared default of None may be None. Variadic entries are converted
  individually.
- The result is converted by the same mechanism, including None for a method
  declaring no result. Already matching values retain their identity.
- Native conversion follows `a.Annotation.cast()`; it does not introduce
  JSON validation, wire representations or a new conversion vocabulary.
- Binding and type conversion failures (TypeError, ValueError, OverflowError)
  during input preparation become `a.exceptions.StrictInputError`.
  Corresponding result conversion failures become
  `a.exceptions.StrictOutputError`. Both are ordinary TypeError subclasses
  preserving the original exception as their cause.
- Exceptions raised by the method body propagate unchanged. In particular, a
  nested StrictInputError is not relabeled by Strict. Distinguishing external
  arguments from internal execution is the controller boundary's responsibility.

```python
try:
	Counter().add('not an integer')
except a.exceptions.StrictInputError:
	print('Invalid argument')
```

## Framework contract

`@classmethod __cast_in__(cls, annotation, value)` is the single specialization
hook used for inputs and outputs. It returns the compatible or converted value
or raises a conversion error. Core uses `a.Annotation`; storage-aware
specializations provide their own conversion without replacing checked
execution. No transport or persistence dependency belongs in Core.

Reflection owns method signatures and method discovery. Strict prepares the
signature once during class declaration and retains the existing native method
wrapper and its metadata (including async identity). No additional public
method is introduced.
