# ==============================================================================
# TEST RELOADABLE
# ==============================================================================
# Verify automatic source reload and persistent service identity.
# ==============================================================================

import os
import tempfile

from unittest.mock import patch

from watchfiles import Change

from almasi import a


class TestReloadable(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Deliver a source event through the common FileManager matcher.
	# ----------------------------------------------------------------------
	@classmethod
	def _change(cls, path):
		worker_thread = a.DataManager.get_thread()
		worker_thread.run(a.tests.TestResourceSubscriptions._settle).get_result(timeout=5)
		a.services.FileManager.receive_updates({(Change.modified, path)})
		worker_thread.run(a.tests.TestResourceSubscriptions._settle).get_result(timeout=5)

	# ==========================================================================
	# PUBLIC METHODS
	# ==========================================================================

	# Source notifications reload services without an external dispatcher.
	# ----------------------------------------------------------------------
	@classmethod
	def test_service_reload(cls):
		with tempfile.TemporaryDirectory(dir=a.__path__, prefix='__reloadable_') as path:
			file_path = os.path.join(path, 'counter.py')
			with open(file_path, 'w', encoding='utf-8') as stream:
				stream.write(
					'from almasi import a\nclass Counter(a.ReloadableSingleton):\n'
					'\tdef initialize(self):\n\t\tself.value = 5\n'
					'\tdef read(self):\n\t\treturn self.value + 1\n'
				)

			directory = a.Directory(a, path, 'almasi.' + os.path.basename(path))
			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				service = directory.Counter
				service.initialize()
				assert service.read() == 6
				seen         = []
				subscription = type(service)._self_reload_future
				type(service).__on_reload__(seen.append)

				with open(file_path, 'w', encoding='utf-8') as stream:
					stream.write(
						'from almasi import a\nclass Counter(a.ReloadableSingleton):\n'
						'\tdef initialize(self):\n\t\traise AssertionError()\n'
						'\tdef read(self):\n\t\treturn self.value + 2\n'
					)
				previous = type(service)
				cls._change(file_path)
				assert previous._self_reload_future is None
				assert service.read() == 7
				assert directory.Counter is service
				assert type(service)._self_reload_future is subscription
				assert seen == [service]

				with open(file_path, 'w', encoding='utf-8') as stream:
					stream.write(
						'from almasi import a\nclass Counter(a.ReloadableSingleton):\n'
						'\tdef read(self):\n\t\treturn self.value + 3\n'
					)

				cls._change(file_path)
				assert service.read() == 8
				assert directory.Counter is service
				assert type(service)._self_reload_future is subscription
				assert seen == [service, service]

				assert not subscription.is_done()
				subscription.cancel()
				assert subscription.is_done()
				del type(service).__reload_callback__

	# Load and observe a singleton without invoking its constructor a second time.
	# ----------------------------------------------------------------------
	@classmethod
	def test_constructor_once_on_load_and_reload(cls):
		with tempfile.TemporaryDirectory(dir=a.__path__, prefix='__reloadable_') as path:
			file_path = os.path.join(path, 'counter.py')
			source    = (
				'from almasi import a\nclass Counter(a.ReloadableSingleton):\n'
				'\tdef __init__(self):\n\t\tself.calls = getattr(self, \'calls\', 0) + 1\n'
				'\tversion = 1\n'
			)
			with open(file_path, 'w', encoding='utf-8') as stream:
				stream.write(source)

			directory = a.Directory(a, path, 'almasi.' + os.path.basename(path))

			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				service = directory.Counter
				try:
					assert service.calls == 1
					previous = type(service)

					with open(file_path, 'w', encoding='utf-8') as stream:
						stream.write(source.replace('version = 1', 'version = 2'))

					os.utime(file_path, (previous.__mtime__ + 2, previous.__mtime__ + 2))
					cls._change(file_path)

					assert type(service) is not previous
					assert service.version == 2
					assert service.calls == 1
				finally:
					type(service)._self_reload_future.cancel()

	# Report initialized instances and retain class-specific listeners after reload.
	# ----------------------------------------------------------------------
	@classmethod
	def test_module_callbacks(cls):
		with tempfile.TemporaryDirectory(dir=a.__path__, prefix='__reloadable_') as path:
			file_path = os.path.join(path, 'handler.py')
			with open(file_path, 'w', encoding='utf-8') as stream:
				stream.write('from almasi import a\nclass Handler(a.ReloadableModule):\n\tpass\n')

			directory = a.Directory(a, path, 'almasi.' + os.path.basename(path))
			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				handler = directory.Handler
				seen         = []
				subscription = handler._self_reload_future
				handler.__on_reload__(seen.append)
				first   = handler()
				second  = handler()

				cls._change(file_path)
				assert type(first) is handler
				assert seen == [first, second]

				with open(file_path, 'w', encoding='utf-8') as stream:
					stream.write('from almasi import a\nclass Handler(a.ReloadableModule):\n\tversion = 2\n')

				cls._change(file_path)
				cls._change(file_path)

				assert seen == [first, second, first, second]
				assert type(first).version == 2
				assert directory.Handler is type(first)
				assert type(first)._self_reload_future is subscription
				del type(first).__reload_callback__

				assert not subscription.is_done()
				subscription.cancel()
				assert subscription.is_done()

	# Preserve singleton identity and restore observation after source removal.
	# ----------------------------------------------------------------------
	@classmethod
	def test_recreated_service(cls):
		with tempfile.TemporaryDirectory(dir=a.__path__, prefix='__reloadable_') as path:
			file_path = os.path.join(path, 'counter.py')
			directory = a.Directory(a, path, 'almasi.' + os.path.basename(path))

			with open(file_path, 'w', encoding='utf-8') as stream:
				stream.write('from almasi import a\nclass Counter(a.ReloadableSingleton):\n\tversion = 1\n')

			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				service = directory.load('counter.py')
				service.state = 7
				previous = type(service)
				resource = previous._self_reload_future

				os.unlink(file_path)
				a.DataManager.get_thread().run(a.tests.TestResourceSubscriptions._settle).get_result(timeout=5)
				a.services.FileManager.receive_updates({(Change.deleted, file_path)})
				a.DataManager.get_thread().run(a.tests.TestResourceSubscriptions._settle).get_result(timeout=5)
				assert previous._self_reload_future is None
				assert resource.is_done()

				with open(file_path, 'w', encoding='utf-8') as stream:
					stream.write('from almasi import a\nclass Counter(a.ReloadableSingleton):\n\tversion = 2\n')

				os.utime(file_path, (previous.__mtime__ + 2, previous.__mtime__ + 2))
				assert directory.load('counter.py') is service
				assert service.version == 2
				assert service.state == 7
				assert previous._self_reload_future is None

				current = type(service)
				assert current._self_reload_future is not resource
				assert not current._self_reload_future.is_done()

				with open(file_path, 'w', encoding='utf-8') as stream:
					stream.write('from almasi import a\nclass Counter(a.ReloadableSingleton):\n\tversion = 3\n')

				os.utime(file_path, (current.__mtime__ + 2, current.__mtime__ + 2))
				cls._change(file_path)
				assert service.version == 3
				assert current._self_reload_future is None
				type(service)._self_reload_future.cancel()

	# Return the current class when reading a recreated ordinary module.
	# ----------------------------------------------------------------------
	@classmethod
	def test_recreated_module(cls):
		with tempfile.TemporaryDirectory(dir=a.__path__, prefix='__reloadable_') as path:
			file_path = os.path.join(path, 'handler.py')
			directory = a.Directory(a, path, 'almasi.' + os.path.basename(path))

			with open(file_path, 'w', encoding='utf-8') as stream:
				stream.write('from almasi import a\nclass Handler(a.ReloadableModule):\n\tversion = 1\n')

			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				previous = directory.load('handler.py')
				instance = previous()

				class Child(previous):
					pass

				assert Child._self_reload_future is None
				os.unlink(file_path)
				a.DataManager.get_thread().run(a.tests.TestResourceSubscriptions._settle).get_result(timeout=5)
				a.services.FileManager.receive_updates({(Change.deleted, file_path)})
				a.DataManager.get_thread().run(a.tests.TestResourceSubscriptions._settle).get_result(timeout=5)
				assert previous._self_reload_future is None

				with open(file_path, 'w', encoding='utf-8') as stream:
					stream.write('from almasi import a\nclass Handler(a.ReloadableModule):\n\tversion = 2\n')

				os.utime(file_path, (previous.__mtime__ + 2, previous.__mtime__ + 2))
				current = directory.load('handler.py')
				assert current is type(instance)
				assert current.version == 2
				assert Child.__bases__ == (current,)
				assert Child._self_reload_future is None
				current._self_reload_future.cancel()

	# A subclass inherits one callback, or replaces it with its own.
	# ----------------------------------------------------------------------
	@classmethod
	def test_inherited_callback(cls):
		class Parent(a.ReloadableModule):
			pass

		class Child(Parent):
			pass

		class Other(Parent):
			pass

		original = []
		replaced = []

		Parent.__on_reload__(original.append)
		Child()
		assert len(original) == 1

		Parent.__on_reload__(replaced.append)
		Child()
		assert len(original) == 1
		assert len(replaced) == 1

		Child.__on_reload__(original.append)
		Child()
		Other()
		assert len(original) == 2
		assert len(replaced) == 2



if __name__ == '__main__':
	TestReloadable.run()
