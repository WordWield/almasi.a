# ==============================================================================
# TEST VIEW
# ==============================================================================
# PURPOSE:
# Verify effective namespace projections, source replacement and observation lifetime.
# ==============================================================================

import gc
import os
import shutil
import tempfile
import weakref
from functools     import partial
from queue         import Queue
from threading     import Event
from time          import monotonic, sleep
from unittest.mock import Mock, patch

from watchfiles import Change

from almasi import a


class TestView(a.Tester):

	# Deliver a deterministic event through the native source matcher.
	# ----------------------------------------------------------------------
	@staticmethod
	def _publish(change, path):
		worker_thread = a.DataManager.get_thread()
		worker_thread.run(a.tests.TestResourceSubscriptions._settle).get_result(timeout=5)
		a.services.FileManager.receive_updates({(change, path)})
		worker_thread.run(a.tests.TestResourceSubscriptions._settle).get_result(timeout=10)

	# Verify recursive discovery, mapping operations and format precedence.
	# ----------------------------------------------------------------------
	@classmethod
	def test_mapping(cls):
		with tempfile.TemporaryDirectory(dir=a.__path__) as root:
			directory = a.Directory(a, root, f'almasi.{os.path.basename(root)}')
			directory.save('settings.json', {'enabled': True})
			directory.save('settings.txt', 'shadowed')
			directory.mkdir('nested').save('other.json', None)
			directory.save('notes.txt', 'excluded')

			callback = Mock()
			view     = directory.view('*.json', callback, recursive=True)
			expected = {'settings': {'enabled': True}, 'nested.other': None}

			assert isinstance(view, a.View)
			assert not isinstance(view, a.Resource)
			assert dict(view) == expected
			assert set(view) == set(expected)
			assert len(view) == 2
			assert 'settings' in view
			assert view.get('missing', 7) == 7
			assert view.get('nested.other', 7) is None
			assert dict(view.items()) == expected
			assert set(view.keys()) == set(expected)
			assert list(view.values()) == list(dict(view).values())
			callback.assert_not_called()

	# Keep shallow topology separate from nested source changes in the same namespace.
	# ----------------------------------------------------------------------
	@classmethod
	def test_recursive_selection(cls):
		with tempfile.TemporaryDirectory(dir=a.__path__) as root:
			directory = a.Directory(a, root, f'almasi.{os.path.basename(root)}')
			nested    = directory.mkdir('nested')
			directory.save('entry.json', 1)
			nested.save('entry.json', 2)

			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				callback  = Mock()
				shallow   = directory.view('*', callback)
				recursive = directory.view('*', recursive=True)

				assert set(shallow) == {'entry', 'nested'}
				assert set(directory.view('*', recursive=False)) == set(shallow)
				assert set(recursive) == {'entry', 'nested', 'nested.entry'}

				nested.save('other.json', 3)
				cls._publish(Change.added, nested.join('other.json'))
				assert recursive['nested.other'] == 3
				assert set(shallow) == {'entry', 'nested'}
				callback.assert_not_called()

				directory.save('other.json', 4)
				cls._publish(Change.added, directory.join('other.json'))
				assert shallow['other'] == 4
				callback.assert_called_once_with(shallow, {'other': a.DataManager.ADDED})

				directory.write('handler.py', 'from almasi import a\nclass Handler(a.Module):\n\tversion = 1\n')
				nested.write('handler.py', 'from almasi import a\nclass Handler(a.Module):\n\tversion = 2\n')

				assert set(directory.view_modules(a.Module)) == {'handler'}
				assert set(directory.view_modules(a.Module, recursive=True)) == {'handler', 'nested.handler'}

	# Select mixed topology, configuration and Python sources before loading.
	# ----------------------------------------------------------------------
	@staticmethod
	def _filter(item):
		return item.is_directory() or item.get_name() == 'config.json' or item.get_name().endswith('.py')

	# Verify directory identity and mixed source events through one projection.
	# ----------------------------------------------------------------------
	@classmethod
	def test_mixed_sources(cls):
		with tempfile.TemporaryDirectory(dir=a.__path__) as root:
			directory = a.Directory(a, root, f'almasi.{os.path.basename(root)}')
			callback  = Mock()

			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				view = directory.view(cls._filter, callback, recursive=True)
				assert dict(view) == {}
				callback.assert_not_called()

				interface = directory.mkdir('http')
				cls._publish(Change.added, interface.get_path())
				selected = view['http']
				assert isinstance(selected, a.Directory)
				assert selected.get_path() == interface.get_path()
				callback.assert_called_once_with(view, {'http': a.DataManager.ADDED})

				callback.reset_mock()
				interface.save('config.json', {'port': 8000})
				cls._publish(Change.added, interface.join('config.json'))
				assert view['http.config'] == {'port': 8000}
				assert view['http'] is selected
				callback.assert_called_once_with(view, {'http.config': a.DataManager.ADDED})

				callback.reset_mock()
				interface.write('excluded.json', '{')
				with patch.object(a.File, 'load', side_effect=AssertionError('Unselected source loaded')) as load:
					cls._publish(Change.added, interface.join('excluded.json'))
					load.assert_not_called()
				assert 'http.excluded' not in view
				callback.assert_not_called()

				interface.write('handler.py', 'from almasi import a\nclass Handler(a.Module):\n\tversion = 1\n')
				cls._publish(Change.added, interface.join('handler.py'))
				assert issubclass(view['http.handler'], a.Module)
				assert view['http.handler'].version == 1
				assert view['http'] is selected
				callback.assert_called_once_with(view, {'http.handler': a.DataManager.ADDED})

				callback.reset_mock()
				shutil.rmtree(interface.get_path())
				cls._publish(Change.deleted, interface.get_path())
				assert not dict(view)
				callback.assert_called_once_with(view, {
					'http': a.DataManager.REMOVED,
					'http.config': a.DataManager.REMOVED,
					'http.handler': a.DataManager.REMOVED
				})

				callback.reset_mock()
				interface = directory.mkdir('http')
				cls._publish(Change.added, interface.get_path())
				assert isinstance(view['http'], a.Directory)
				callback.assert_called_once_with(view, {'http': a.DataManager.ADDED})

	# Preserve glob selection over all effective carriers, including empty directories.
	# ----------------------------------------------------------------------
	@classmethod
	def test_directory_glob(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.directory_glob')
			directory.mkdir('empty')
			directory.save('entry.json', 1)

			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				view = directory.view('*')
				assert set(view) == {'empty', 'entry'}
				assert isinstance(view['empty'], a.Directory)
				assert view['entry'] == 1
				assert set(directory.view('*.json')) == {'entry'}

	# Retain valid data on failure and publish additions and removals after loading.
	# ----------------------------------------------------------------------
	@classmethod
	def test_changes(cls):
		with tempfile.TemporaryDirectory(dir=a.__path__) as root:
			directory = a.Directory(a, root, f'almasi.{os.path.basename(root)}')
			path      = directory.join('settings.json')
			directory.save('settings.json', 1)

			callback = Mock()

			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				view = directory.view('*.json', callback, recursive=True)
				directory.write('settings.json', '{')
				cls._publish(Change.modified, path)
				assert view['settings'] == 1
				callback.assert_not_called()

				directory.save('settings.json', 22)
				cls._publish(Change.modified, path)
				assert view['settings'] == 22
				callback.assert_called_once_with(view, {'settings': a.DataManager.CHANGED})

				callback.reset_mock()
				nested = directory.mkdir('nested')
				nested.save('new.json', 3)
				cls._publish(Change.added, nested.join('new.json'))
				assert view['nested.new'] == 3
				callback.assert_called_once_with(view, {'nested.new': a.DataManager.ADDED})

				callback.reset_mock()
				os.unlink(path)
				cls._publish(Change.deleted, path)
				assert 'settings' not in view
				callback.assert_called_once_with(view, {'settings': a.DataManager.REMOVED})

				callback.reset_mock()

	# Retain consistent enumeration while newer catalog versions are published.
	# ----------------------------------------------------------------------
	@classmethod
	def test_catalog_versions(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.catalog_versions')
			directory.save('first.json', 1)

			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				view   = directory.view('*.json')
				keys   = view.keys()
				values = view.values()
				items  = view.items()
				names  = iter(view)

				directory.save('first.json', 22)
				cls._publish(Change.modified, directory.join('first.json'))
				directory.save('second.json', 3)
				cls._publish(Change.added, directory.join('second.json'))

				assert list(keys) == ['first']
				assert list(values) == [1]
				assert dict(items) == {'first': 1}
				assert list(names) == ['first']
				assert dict(view.items()) == {'first': 22, 'second': 3}

	# Observe the namespace winner across inherited additions and overrides.
	# ----------------------------------------------------------------------
	@classmethod
	def test_inheritance(cls):
		with tempfile.TemporaryDirectory() as parent_root, tempfile.TemporaryDirectory() as child_root:
			parent = a.tests.TestFilesystem._library('view_parent', parent_root, a.A)
			child  = a.tests.TestFilesystem._library('view_child', child_root, type(parent))
			base   = parent.mkdir('components')
			local  = child.mkdir('components')

			base.save('entry.json', 1)

			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				callback = Mock()
				view     = local.view('*.json', callback, recursive=True)
				assert dict(view) == {'entry': 1}

				local.save('entry.json', 2)
				cls._publish(Change.added, local.join('entry.json'))
				assert view['entry'] == 2
				callback.assert_called_once_with(view, {'entry': a.DataManager.CHANGED})

				callback.reset_mock()
				base.save('entry.json', 33)
				cls._publish(Change.modified, base.join('entry.json'))
				assert view['entry'] == 2
				callback.assert_not_called()

				os.unlink(local.join('entry.json'))
				cls._publish(Change.deleted, local.join('entry.json'))
				assert view['entry'] == 33
				callback.assert_called_once_with(view, {'entry': a.DataManager.CHANGED})

				callback.reset_mock()
				base.mkdir('new_branch').save('inherited.json', 4)
				cls._publish(Change.added, base.join('new_branch', 'inherited.json'))
				assert view['new_branch.inherited'] == 4
				callback.assert_called_once_with(view, {'new_branch.inherited': a.DataManager.ADDED})

				callback.reset_mock()

	# Hold a published callback until its destination has terminated.
	# ----------------------------------------------------------------------
	@staticmethod
	def _deliver_after_stop(worker, entered, release, outcomes, called, view, changes):
		assert view['probe'] == 'changed'
		assert changes['probe'] == a.DataManager.CHANGED
		entered.set()
		assert release.wait(10)
		outcomes.append(worker.run(called.set))

	# A retained callback may arrive after its consumer releases the View.
	# ----------------------------------------------------------------------
	@classmethod
	def test_shutdown_delivery(cls):
		worker   = a.Thread()
		entered  = Event()
		release  = Event()
		called   = Event()
		outcomes = []
		worker.start()

		with tempfile.TemporaryDirectory(dir=a.__path__) as root:
			directory = a.Directory(a, root, 'almasi.' + os.path.basename(root))
			directory.save('probe.txt', 'initial')
			path     = directory.join('probe.txt')
			callback = partial(cls._deliver_after_stop, worker, entered, release, outcomes, called)

			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				view = directory.view('*.txt', callback)
				assert view['probe'] == 'initial'
				directory.save('probe.txt', 'changed')
				publisher = a.Thread()
				publisher.start()

				try:
					delivery = publisher.run(cls._publish, Change.modified, path)
					assert entered.wait(10)
					del view
					worker.stop()
				finally:
					release.set()
					publisher.stop()
					worker.stop()

				assert delivery.is_done()
				assert len(outcomes) == 1 and not called.is_set()
				assert outcomes[0].status == a.Future.CANCELLED

	# Verify named sources share one subscription and release only their own membership.
	# ----------------------------------------------------------------------
	@classmethod
	def test_named_sources(cls):
		with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as other_root:
			directory = a.Directory(a, root, 'test.view_root')
			other     = a.Directory(a, other_root, 'test.view_other')
			nested    = other.mkdir('nested')
			directory.mkdir('extra').save('local.json', 1)
			other.save('entry.json', 2)
			nested.save('entry.json', 3)
			file = other.touch('entry.json')

			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				view          = directory.view('*.json', recursive=True)
				worker_thread = a.DataManager.get_thread()
				worker_thread.run(a.tests.TestResourceSubscriptions._settle).get_result(timeout=5)
				registration, = (
					key for key, (resource, _) in a.DataManager._resources.copy().items()
					if directory.get_path() in resource.observed_ids
				)
				resource = a.DataManager._resources[registration][0]
				assert dict(view) == {'extra.local': 1}

				view.add(other, 'extra').get_result(timeout=5)
				assert dict(view) == {'extra.entry': 2, 'extra.nested.entry': 3}
				assert other.get_path() in resource.observed_ids

				view.add(file, 'single').get_result(timeout=5)
				assert view['single'] == 2
				assert a.DataManager._resources[registration][0] is resource

				other.save('entry.json', 22)
				cls._publish(Change.modified, file.get_path())
				assert view['extra.entry'] == view['single'] == 22

				view.remove('extra').get_result(timeout=5)
				assert dict(view) == {'extra.local': 1, 'single': 22}
				assert file.get_path() in resource.observed_ids
				assert nested.get_path() not in resource.observed_ids

				os.unlink(file.get_path())
				cls._publish(Change.deleted, file.get_path())
				assert 'single' not in view
				other.save('entry.json', 4)
				cls._publish(Change.added, file.get_path())
				assert view['single'] == 4

				view.remove('single').get_result(timeout=5)
				assert dict(view) == {'extra.local': 1}
				assert other.get_path() not in resource.observed_ids
				assert file.get_path() not in resource.observed_ids
				assert registration in a.DataManager._resources

				reference = weakref.ref(view)
				del view
				deadline = monotonic() + 5
				while registration in a.DataManager._resources and monotonic() < deadline:
					worker_thread.run(a.tests.TestResourceSubscriptions._settle).get_result(timeout=5)
					gc.collect()

				assert reference() is None
				assert registration not in a.DataManager._resources

	# Keep the observation alive exactly as long as its consumer retains the view.
	# ----------------------------------------------------------------------
	@classmethod
	def test_lifetime(cls):
		with tempfile.TemporaryDirectory(dir=a.__path__) as root:
			directory = a.Directory(a, root, f'almasi.{os.path.basename(root)}')

			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				first     = directory.view('*.json')
				second    = directory.view('*.json')
				reference = weakref.ref(first)
				worker_thread = a.DataManager.get_thread()
				worker_thread.run(a.tests.TestResourceSubscriptions._settle).get_result(timeout=5)
				registrations = {
					key for key, (resource, _) in a.DataManager._resources.copy().items()
					if directory.get_path() in resource.observed_ids
				}
				assert len(registrations) == 2

				del first
				deadline = monotonic() + 5
				while all(key() is not None for key in registrations) and monotonic() < deadline:
					worker_thread.run(a.tests.TestResourceSubscriptions._settle).get_result(timeout=5)
					gc.collect()

				worker_thread.run(a.sleep, 0).get_result(timeout=5)
				assert reference() is None
				assert len(registrations - set(a.DataManager._resources)) == 1
				assert second is not None

	# Preserve singleton state and replace ordinary classes in either delivery order.
	# ----------------------------------------------------------------------
	@classmethod
	def test_module_reload(cls):
		for view_first in (True, False):
			with tempfile.TemporaryDirectory(dir=a.__path__) as root:
				directory = a.Directory(a, root, f'almasi.{os.path.basename(root)}')
				source    = 'from almasi import a\nclass Counter(a.ReloadableSingleton):\n\tversion = 1\n'
				ordinary  = 'from almasi import a\nclass Handler(a.Module):\n\tversion = 1\n'
				directory.write('counter.py', source)
				directory.write('handler.py', ordinary)
				directory.write('unrelated.txt', 'ignored')
				directory.mkdir('not_a_module.py')
				directory.mkdir('nested')

				with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
					if not view_first:
						service = directory.load('counter.py')

					callback = Mock()
					view     = directory.view_modules(a.Module, callback)
					service  = view['counter']
					previous = type(service)
					handler  = view['handler']
					service.state = 17
					seen = []
					previous.__on_reload__(seen.append)

					try:
						assert isinstance(view, a.ModuleView)
						assert set(view) == {'counter', 'handler'}

						# Finish the initial catch-up before changing the source twice (write and utime).
						worker_thread = a.DataManager.get_thread()
						worker_thread.run(a.tests.TestResourceSubscriptions._settle).get_result(timeout=5)
						callback.assert_not_called()

						directory.write('counter.py', source.replace('version = 1', 'version = 2'))
						path = directory.join('counter.py')
						os.utime(path, (previous.__mtime__ + 2, previous.__mtime__ + 2))
						cls._publish(Change.modified, path)

						assert view['counter'] is service
						assert type(service) is not previous
						assert service.version == 2
						assert service.state == 17
						assert seen == [service]
						callback.assert_called_once_with(view, {'counter': a.DataManager.CHANGED})

						callback.reset_mock()
						directory.write('handler.py', ordinary.replace('version = 1', 'version = 2'))
						path = directory.join('handler.py')
						os.utime(path, (handler.__mtime__ + 2, handler.__mtime__ + 2))
						cls._publish(Change.modified, path)

						assert view['handler'] is not handler
						assert view['handler'].version == 2
						callback.assert_called_once_with(view, {'handler': a.DataManager.CHANGED})
					finally:
						callback.reset_mock()
						type(service)._self_reload_future.cancel()

	# Separate raw access from plugin interpretation at the three native levels.
	# ----------------------------------------------------------------------
	@classmethod
	def test_file_access(cls):
		with tempfile.TemporaryDirectory() as root:
			library   = a.tests.TestFilesystem._library('view_access', root, a.A)
			directory = library.mkdir('data')
			library.write('settings.json', '{"value": 1}')
			directory.save('settings.json', {'value': 2})
			file = directory.touch('settings.json')

			assert library.read('settings.json') == '{"value": 1}'
			assert library.load('settings.json') == {'value': 1}
			assert directory.load('settings.json') == {'value': 2}
			assert file.load() == {'value': 2}
			assert file.read(binary=True) == directory.read('settings.json', binary=True)

			file.write('{"value": 3}')
			assert file.load() == {'value': 3}
			file.save({'value': 4})
			assert directory.load('settings.json') == {'value': 4}

			directory.write('source.py', 'from almasi import a\nclass Source(a.Module):\n\tversion = 1\n')

			with a.services.Tracker.track_reads() as resource:
				directory.load('source.py')
				assert directory.join('source.py') not in resource.observed_ids
				assert 'class Source' in directory.read('source.py')
				directory.load('settings.json')

			assert {directory.join('source.py'), directory.join('settings.json')} <= resource.observed_ids

	# Capture the published mapping at the time a real event reaches the consumer.
	# ----------------------------------------------------------------------
	@staticmethod
	def _record(events, view, changes):
		events.put((dict(view), dict(changes)))

	# Verify live filesystem delivery without injecting events or mocking the watcher.
	# ----------------------------------------------------------------------
	@classmethod
	def test_watchfiles(cls):
		with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as other_root:
			directory = a.Directory(a, root, 'test.live_view')
			directory.save('settings.json', 1)
			events = Queue()
			view   = directory.view('*.json', partial(cls._record, events), recursive=True)

			assert dict(view) == {'settings': 1}
			assert events.empty()

			# Resource registration precedes the asynchronous native watcher startup.
			# ----------------------------------------------------------------------
			sleep(0.5)
			directory.save('settings.json', 22)
			assert events.get(timeout=5) == (
				{'settings': 22}, {'settings': a.DataManager.CHANGED}
			)

			nested = directory.mkdir('nested')
			nested.save('entry.json', 3)
			assert events.get(timeout=5) == (
				{'settings': 22, 'nested.entry': 3}, {'nested.entry': a.DataManager.ADDED}
			)

			os.unlink(directory.join('settings.json'))
			assert events.get(timeout=5) == (
				{'nested.entry': 3}, {'settings': a.DataManager.REMOVED}
			)
			assert dict(view) == {'nested.entry': 3}

			other = a.Directory(a, other_root, 'test.live_library')
			other.save('entry.json', 4)
			view.add(other, 'library').get_result(timeout=5)
			assert events.get(timeout=5) == (
				{'nested.entry': 3, 'library.entry': 4}, {'library.entry': a.DataManager.ADDED}
			)

			sleep(0.5)
			other.save('entry.json', 5)
			assert events.get(timeout=5) == (
				{'nested.entry': 3, 'library.entry': 5}, {'library.entry': a.DataManager.CHANGED}
			)

			view.remove('library').get_result(timeout=5)
			assert events.get(timeout=5) == (
				{'nested.entry': 3}, {'library.entry': a.DataManager.REMOVED}
			)
			other.save('entry.json', 6)
			nested.save('entry.json', 7)
			assert events.get(timeout=5) == (
				{'nested.entry': 7}, {'nested.entry': a.DataManager.CHANGED}
			)

			del view
			gc.collect()

	# Verify native directory events, including an empty subtree and its recreation.
	# ----------------------------------------------------------------------
	@classmethod
	def test_watch_directories(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.live_topology')
			events    = Queue()
			view      = directory.view(cls._filter, partial(cls._record, events), recursive=True)
			assert not view

			sleep(0.5)
			interface = directory.mkdir('http')
			values, changes = events.get(timeout=5)
			assert isinstance(values['http'], a.Directory)
			assert changes == {'http': a.DataManager.ADDED}

			interface.save('config.json', {'port': 8000})
			values, changes = events.get(timeout=5)
			assert values['http.config'] == {'port': 8000}
			assert changes == {'http.config': a.DataManager.ADDED}

			os.unlink(interface.join('config.json'))
			os.rmdir(interface.get_path())
			values, changes = events.get(timeout=5)
			if values:
				values, changes = events.get(timeout=5)

			assert not values
			assert changes['http'] == a.DataManager.REMOVED

			directory.mkdir('http')
			values, changes = events.get(timeout=5)
			assert isinstance(values['http'], a.Directory)
			assert changes == {'http': a.DataManager.ADDED}

			del view
			gc.collect()
