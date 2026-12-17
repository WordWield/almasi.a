# ==============================================================================
# TEST RESOLUTION
# ==============================================================================
# Verify on-demand resolution, iteration, and file-carrier ownership.
# ==============================================================================

import os
import shutil
import sys

from unittest.mock import Mock

from almasi import a


class TestResolution(a.Tester):

	# ----------------------------------------------------------------------
	@classmethod
	def _source_root(cls):
		path = os.path.join(a.__path__, 'tests_runtime')
		os.makedirs(path, exist_ok=True)
		return path

	# ----------------------------------------------------------------------
	@classmethod
	def _write_source(cls, relative_path, source):
		path = os.path.join(cls._source_root(), relative_path)
		root = os.path.dirname(path)

		os.makedirs(root, exist_ok=True)

		with open(path, 'w') as file:
			file.write(source)

		return path

	# ----------------------------------------------------------------------
	@classmethod
	def _remove_runtime(cls):
		path = os.path.join(a.__path__, 'tests_runtime')

		if os.path.isdir(path):
			for module_name in list(sys.modules):
				if module_name.startswith(os.path.realpath(path)):
					del sys.modules[module_name]

			shutil.rmtree(path)

		a.__children__.pop('tests_runtime', None)
		a.__dict__.pop('tests_runtime', None)
		a.__cached_names__.discard('tests_runtime')

	# ----------------------------------------------------------------------
	@classmethod
	def test_attribute_access_is_eager_and_caches_carrier(cls):
		cls._remove_runtime()

		try:
			cls._write_source(
				'eager_carrier.py',
				(
					'from almasi import a\n\n'
					'class EagerCarrier(a.Module):\n'
					'\tvalue = 11\n'
				)
			)
			EagerCarrier = a.tests_runtime.EagerCarrier
			directory    = a.__children__['tests_runtime']
			carrier      = directory.__children__['EagerCarrier']

			assert EagerCarrier.value == 11
			assert isinstance(directory, a.Directory)
			assert isinstance(carrier, a.File)
			assert directory.__dict__['EagerCarrier'] is EagerCarrier
		finally:
			cls._remove_runtime()

	# ----------------------------------------------------------------------
	@classmethod
	def test_directory_iteration_is_deferred_discovery(cls):
		cls._remove_runtime()

		try:
			cls._write_source(
				'iter_one.py',
				(
					'from almasi import a\n\n'
					'class IterOne(a.Module):\n'
					'\tvalue = 1\n'
				)
			)
			cls._write_source(
				'iter_two.py',
				(
					'from almasi import a\n\n'
					'class IterTwo(a.Module):\n'
					'\tvalue = 2\n'
				)
			)

			cls._write_source('__pycache__/iter_one.cpython-311.pyc', 'bytecode')

			directory = a.tests_runtime
			assert not hasattr(directory, '__pycache__')
			children  = list(directory)
			routes    = sorted(child.get_route() for child in children)

			assert routes == [
				'almasi.a.tests_runtime.IterOne',
				'almasi.a.tests_runtime.IterTwo',
			]
			assert all(isinstance(child, a.File) for child in children)
			assert 'IterOne' not in directory.__dict__
			assert 'IterTwo' not in directory.__dict__
		finally:
			cls._remove_runtime()

	# ----------------------------------------------------------------------
	@classmethod
	def test_file_read_invokes_loader_each_time(cls):
		load = Mock(side_effect=[{'count': 1}, {'count': 2}])
		file = a.File(a, __file__, 'almasi.tests.FileRead', load)
		one  = file.load()
		two  = file.load()

		assert one == {'count': 1}
		assert two == {'count': 2}
		assert load.call_count == 2

	# ----------------------------------------------------------------------
	@classmethod
	def test_directory_read_returns_self(cls):
		directory = a.Directory(a, a.__path__, 'almasi')

		assert directory.load() is directory
		assert directory.is_directory()

	# ----------------------------------------------------------------------
	@classmethod
	def test_directory_missing_attribute_raises(cls):
		cls._remove_runtime()
		error = None

		try:
			cls._source_root()
			directory = a.tests_runtime

			try:
				directory.NoSuchCarrier
			except AttributeError as e:
				error = e

			assert error is not None
			assert 'NoSuchCarrier' in str(error)
		finally:
			cls._remove_runtime()

	# ----------------------------------------------------------------------
	# @classmethod
	# def test_child_directory_falls_back_to_parent_directory(cls):
	# 	cls._remove_runtime()
	# 	child_path = os.path.join(a.__path__, 'tests_runtime_child')
	# 	module     = sys.modules[__name__]

	# 	try:
	# 		os.makedirs(os.path.join(child_path, 'tests_runtime', 'parent_dir'), exist_ok=True)
	# 		cls._write_source(
	# 			'parent_dir/parent_thing.py',
	# 			(
	# 				'from almasi import a\n\n'
	# 				'class ParentThing(a.Module):\n'
	# 				'\tvalue = 31\n'
	# 			)
	# 		)

	# 		class ResolutionChild(a.A, path=child_path):
	# 			def initialize(self):
	# 				pass

	# 		directory = ResolutionChild.tests_runtime.parent_dir
	# 		thing     = directory.ParentThing

	# 		assert thing.value == 31
	# 		assert directory.get_path() == os.path.realpath(os.path.join(child_path, 'tests_runtime', 'parent_dir'))
	# 		assert thing.__route__ == 'resolutionchild.tests_runtime.parent_dir.ParentThing'
	# 	finally:
	# 		cls._remove_runtime()

	# 		if os.path.isdir(child_path):
	# 			for module_name in list(sys.modules):
	# 				if module_name.startswith(os.path.realpath(child_path)):
	# 					del sys.modules[module_name]

	# 			shutil.rmtree(child_path)

	# 		if 'resolutionchild' in module.__dict__:
	# 			del module.__dict__['resolutionchild']

	# 		if 'resolutionchild' in sys.modules:
	# 			del sys.modules['resolutionchild']


if __name__ == '__main__':
	TestResolution.run()
