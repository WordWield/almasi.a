# ==============================================================================
# TEST LIBRARY EXTENSION
# ==============================================================================
# Verify canonical identity, inherited loading, and explicit initialization.
# ==============================================================================

import importlib
import os
import runpy
import sys
import tempfile

from almasi import a

from contextlib    import contextmanager
from unittest      import TestCase
from unittest.mock import patch


class TestExtend(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Isolate module publication and restore shared library ownership.
	# ----------------------------------------------------------------------
	@staticmethod
	@contextmanager
	def _runtime():
		state = a.Imports.__lib__, a.Tester.__lib__, a.Undefined.__lib__

		try:
			with tempfile.TemporaryDirectory() as root, patch.dict(sys.modules), patch.object(sys, 'path', list(sys.path)):
				yield root
		finally:
			a.Imports.__lib__, a.Tester.__lib__, a.Undefined.__lib__ = state

	# Write an importable library with its own filesystem root.
	# ----------------------------------------------------------------------
	@staticmethod
	def _source(root, name, code):
		directory = os.path.join(root, name)
		os.makedirs(os.path.join(directory, 'root'))
		path = os.path.join(directory, f'{name}.py')

		with open(path, 'w') as file:
			file.write(code)

		return directory

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Preserve native imports, MRO, source ownership, and service identity.
	# ----------------------------------------------------------------------
	@classmethod
	def test_extend_preserves_library_resolution(cls):
		with cls._runtime() as root:
			parent_dir = cls._source(root, 'extend_parent', '''from almasi import a

extend_parent = a.extend('extend_parent')
''')
			child_dir  = cls._source(root, 'extend_child', '''import extend_parent

extend_child = extend_parent.extend('extend_child')
''')
			os.makedirs(os.path.join(parent_dir, 'root', 'api'))

			with open(os.path.join(parent_dir, 'root', 'api', 'shared.py'), 'w') as file:
				file.write('from almasi import a\n\nclass Shared(a.Singleton):\n\tpass\n')

			sys.path[:0] = [child_dir, parent_dir]
			child  = importlib.import_module('extend_child')
			parent = importlib.import_module('extend_parent')

			assert sys.modules['extend_parent'] is parent
			assert sys.modules['extend_child'] is child
			assert parent.__short_name__ == 'extend_parent'
			assert child.__short_name__ == 'extend_child'
			assert type(child).__bases__ == (type(parent),)
			assert child.__path__ == os.path.join(os.path.realpath(child_dir), 'root')
			assert parent.api.Shared is child.api.Shared
			assert sys.modules[type(child.api.Shared).__module__].__lib__ is parent

	# Publish inherited decorator classes through the same native namespace.
	# ----------------------------------------------------------------------
	@classmethod
	def test_decorator_namespace(cls):
		# Keep canonical Core modules outside the disposable library scope.
		# --------------------------------------------------------------
		annotation = a.Annotation
		strict     = a.base.Strict
		decorator  = a.base.Decorator

		with cls._runtime() as root:
			parent_dir = cls._source(root, 'decorator_parent', '''from almasi import a

decorator_parent = a.extend('decorator_parent')
''')
			child_dir = cls._source(root, 'decorator_child', '''import decorator_parent

decorator_child = decorator_parent.extend('decorator_child')
''')
			parent_decorators = os.path.join(parent_dir, 'root', 'decorators')
			child_decorators  = os.path.join(child_dir, 'root', 'decorators')

			os.makedirs(parent_decorators)
			os.makedirs(child_decorators)

			with open(os.path.join(parent_decorators, 'mark.py'), 'w') as source:
				source.write('''from almasi import a

class Mark(a.base.Decorator):

	def __init__(self, label='default'):
		self._label = label

	def __call__(self, method):
		method.label = self._label
		return method
''')

			with open(os.path.join(child_decorators, 'local_mark.py'), 'w') as source:
				source.write('''from almasi import a

class LocalMark(a.base.Decorator):

	def __call__(self, method):
		method.label = 'local'
		return method
''')

			with open(os.path.join(parent_decorators, 'ordinary.py'), 'w') as source:
				source.write('from almasi import a\n\nclass Ordinary(a.Module):\n\tpass\n')

			sys.path[:0] = [child_dir, parent_dir]
			child  = importlib.import_module('decorator_child')
			parent = importlib.import_module('decorator_parent')

			assert parent.Annotation is annotation
			assert issubclass(parent.mark, decorator)
			assert parent.mark is parent.decorators.Mark
			assert child.mark is child.decorators.Mark is parent.mark
			assert child.local_mark is child.decorators.LocalMark
			assert not hasattr(parent, 'local_mark')
			assert not hasattr(parent, 'ordinary')

			class Example(strict):

				@child.mark
				def bare(self, value: int) -> int:
					return value

				@child.mark('configured')
				def configured(self, value: int) -> int:
					return value

				@child.local_mark
				async def local(self, value: int) -> int:
					return value

			example = Example()

			assert example.bare.label == 'default'
			assert example.configured.label == 'configured'
			assert example.local.label == 'local'
			assert example.bare('7') == 7
			assert example.__get_method__('configured', label='configured') is not None
			assert example.__get_method_signature__('local')['is_async']

			child.save('mark.json', 12)
			assert child.mark == 12
			assert child.decorators.Mark is parent.mark

	# Resolve a local Annotation even after the Core implementation is cached.
	# ----------------------------------------------------------------------
	@classmethod
	def test_annotation_local_priority(cls):
		with cls._runtime() as root:
			core = a.Annotation
			parent_dir = cls._source(root, 'annotation_parent', '''from almasi import a

annotation_parent = a.extend('annotation_parent')
''')
			child_dir = cls._source(root, 'annotation_child', '''import annotation_parent

annotation_child = annotation_parent.extend('annotation_child')
''')
			with open(os.path.join(child_dir, 'root', 'annotation.py'), 'w') as source:
				source.write('from almasi import a\n\nclass Annotation(a.Annotation):\n\tlocal = True\n')

			sys.path[:0] = [child_dir, parent_dir]
			parent = importlib.import_module('annotation_parent')
			child  = importlib.import_module('annotation_child')

			assert parent.Annotation is core
			assert child.Annotation is not core
			assert issubclass(child.Annotation, core)
			assert child.Annotation.local
			assert child.Annotation(int).matches(1)
			assert a.Annotation is core

	# Import inherited Python definitions and prefer local files on collision.
	# ----------------------------------------------------------------------
	@classmethod
	def test_import_python_inherited(cls):
		with cls._runtime() as root:
			parent_dir = cls._source(root, 'import_parent', '''from almasi import a

import_parent = a.extend('import_parent')
''')
			child_dir = cls._source(root, 'import_child', '''import import_parent

import_child = import_parent.extend('import_child')
''')
			parent_schemas = os.path.join(parent_dir, 'root', 'schemas')
			child_schemas  = os.path.join(child_dir, 'root', 'schemas')
			os.makedirs(parent_schemas)
			os.makedirs(child_schemas)

			for name, value in (('shared.py', 11), ('preferred.py', 12)):
				with open(os.path.join(parent_schemas, name), 'w') as source:
					source.write(f'VALUE = {value}\n')

			with open(os.path.join(child_schemas, 'preferred.py'), 'w') as source:
				source.write('VALUE = 22\n')

			sys.path[:0] = [child_dir, parent_dir]
			child  = importlib.import_module('import_child')
			parent = importlib.import_module('import_parent')

			shared    = child.schemas.import_python('shared')
			preferred = child.schemas.import_python('preferred.py')

			assert shared.VALUE == 11
			assert shared.__lib__ is parent
			assert shared.__route__ == 'import_child.schemas.shared'
			assert preferred.VALUE == 22
			assert preferred.__lib__ is child
			assert preferred.__route__ == 'import_child.schemas.preferred'
			assert child.schemas.import_python('shared.py') is shared

	# Reject legacy class declarations; library creation is explicit.
	# ----------------------------------------------------------------------
	@classmethod
	def test_extend_rejects_class_declaration(cls):
		with cls._runtime() as root:
			directory = cls._source(root, 'extend_legacy', '''from almasi import a

class ExtendLegacy(a.A):
\tpass
''')
			sys.path.insert(0, directory)
			with TestCase().assertRaisesRegex(TypeError, 'a.extend'):
				importlib.import_module('extend_legacy')

	# Keep __main__ intact and run entry-point code only for direct execution.
	# ----------------------------------------------------------------------
	@classmethod
	def test_extend_from_main(cls):
		with cls._runtime() as root:
			app_dir = cls._source(root, 'extend_app', '''from almasi import a

extend_app = a.extend('extend_app')

if __name__ == '__main__':
\textend_app.started = True
''')
			main   = sys.modules['__main__']
			result = runpy.run_path(os.path.join(app_dir, 'extend_app.py'), run_name='__main__')
			app    = result['extend_app']

			assert sys.modules['__main__'] is main
			assert sys.modules['extend_app'] is app
			assert app.started is True
			assert app.__name__ == 'extend_app'
			assert app.__short_name__ == 'extend_app'

	# Accept an underscore-prefixed entry while preserving standalone publication.
	# ----------------------------------------------------------------------
	@classmethod
	def test_extend_from_prefixed_main(cls):
		with cls._runtime() as root:
			app_dir = cls._source(root, 'extend_app', '''from almasi import a

extend_app = a.extend('extend_app')
''')
			entry = os.path.join(app_dir, '_extend_app.py')
			os.rename(os.path.join(app_dir, 'extend_app.py'), entry)

			main   = sys.modules['__main__']
			result = runpy.run_path(entry, run_name='__main__')
			app    = result['extend_app']

			assert sys.modules['__main__'] is main
			assert sys.modules['extend_app'] is app
			assert app.__name__ == 'extend_app'
			assert app.__short_name__ == 'extend_app'
			assert app.__path__ == os.path.join(os.path.realpath(app_dir), 'root')

	# Reject names unrelated to the source module.
	# ----------------------------------------------------------------------
	@classmethod
	def test_extend_rejects_mismatched_source(cls):
		with cls._runtime() as root:
			directory = cls._source(root, 'extend_named', '''from almasi import a

extend_named = a.extend('another_name')
''')
			sys.path.insert(0, directory)
			error = None

			try:
				importlib.import_module('extend_named')
			except ValueError as exception:
				error = str(exception)

			assert error is not None
			assert 'must match' in error

	# Reject noncanonical snake_case names before publishing anything.
	# ----------------------------------------------------------------------
	@classmethod
	def test_extend_rejects_invalid_name(cls):
		with cls._runtime() as root:
			directory = cls._source(root, 'extend_invalid', '''from almasi import a

extend_invalid = a.extend('InvalidName')
''')
			sys.path.insert(0, directory)
			error = None

			try:
				importlib.import_module('extend_invalid')
			except ValueError as exception:
				error = str(exception)

			assert error is not None
			assert 'Invalid library name' in error
