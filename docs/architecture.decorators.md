# Native decorators and exceptions

## Decorators

`a.base.Decorator` is the base for class-defined decorators. Place each concrete
decorator class in its own snake_case Python file under a library's
`root/decorators/`. The inherited namespace exposes the class by its normal
capitalized name and, lazily, through the library's lower-case root name.

For a library named demo:

```python
# root/decorators/mark.py
from almasi import a

class Mark(a.base.Decorator):

	def __init__(self, label='default'):
		self._label = label

	def __call__(self, method):
		method.label = self._label
		return method
```

```python
assert demo.mark is demo.decorators.Mark

class Example(demo.Module):

	@demo.mark
	def first(self):
		return 1

	@demo.mark('custom')
	def second(self):
		return 2
```

The base class owns the construction convention: a bare Python function is
applied immediately after default initialization; other arguments initialize
a decorator instance, which Python then calls with the declared method.
Concrete decorators implement `__call__(self, method)` and may declare their
own configuration through `__init__`. They own preservation of method metadata
and coroutine identity when they transform a function.

Ordinary library attributes and native root resources retain precedence.
Decorator aliases resolve the inherited decorators directory on demand; they
are not separately registered or cached. Only subclasses of
`a.base.Decorator` receive this shorthand. The directory's existing native
resolution determines class identity, inheritance and local overrides.
Core does not know about HTTP, MCP or any other descendant library.

## Exceptions

Python source carriers also accept ordinary subclasses of Python
`Exception`, without requiring inheritance from Module. Exception files
follow the existing class/file naming convention and may be placed under
`root/exceptions/`.

```python
from almasi import a

assert issubclass(a.exceptions.StrictInputError, TypeError)
assert issubclass(a.exceptions.StrictOutputError, TypeError)
```

They use the native Python loader and retain normal exception construction,
identity and chaining. The exception namespace does not flatten into the
library root.
