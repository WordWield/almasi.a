# ==============================================================================
# TEST RESOURCE SUBSCRIPTIONS
# ==============================================================================
# PURPOSE:
# Verify the common Resource lifecycle and physical filesystem membership.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Assertions for registration, matching, release and native file events.
# Delegates: Observation to FileManager and membership to Resource.
# ==============================================================================

import asyncio
import gc
import os
import shutil
import tempfile

from contextlib    import aclosing
from queue         import Queue
from threading     import Event
from time          import sleep
from unittest.mock import Mock, patch

from watchfiles import Change

from almasi import a


class TestResourceSubscriptions(a.Tester):

	_observations = {}  # Test-owned consumer executions, separate from native watchers.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Deliver native-shaped batches to verify matching independently of OS timing.
	# ----------------------------------------------------------------------
	@classmethod
	def _publish(cls, *changes):
		a.services.FileManager.receive_updates(set(changes))
		cls._flush()

	# Consume a real Stream and signal readiness after its initial delivery.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _consume(resource, callback, ready):
		try:
			stream = a.stream(resource, values=False)
			async with aclosing(aiter(stream)) as iterator:
				if any(isinstance(identifier, str) for identifier in resource.observed_ids):
					callback(await anext(iterator))
				ready.set()
				async for changes in iterator:
					callback(changes)
		finally:
			stream = None
			ready.set()

	# Own a test consumer separately from the source's possibly blocked thread.
	# ----------------------------------------------------------------------
	@classmethod
	def _observe(cls, source, callback):
		resource = source if isinstance(source, a.Resource) else source.get_resource()
		ready    = Event()

		consumer_thread = a.Thread()
		consumer_thread.start()
		consumer_future = consumer_thread.run(cls._consume, resource, callback, ready)
		cls._observations[resource] = consumer_thread, consumer_future
		assert ready.wait(5)

		return resource

	# Retire test-owned consumption and wait for actual execution cleanup.
	# ----------------------------------------------------------------------
	@classmethod
	def _release(cls, resource):
		entry = cls._observations.pop(resource, None)
		if entry is not None:
			consumer_thread, consumer_future = entry
			consumer_future.cancel(asyncio.CancelledError())
			consumer_thread.stop()
			del entry, consumer_future
			gc.collect()

	# Let already queued delivery and consumer resumption complete.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _settle():
		await asyncio.sleep(0)
		await asyncio.sleep(0)

	# Drain scheduled deliveries before asserting native batch effects.
	# ----------------------------------------------------------------------
	@classmethod
	def _flush(cls):
		for consumer_thread, _ in tuple(cls._observations.values()):
			consumer_thread.run(cls._settle).get_result(timeout=5)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Keep data access independent from observation and preserve carrier identity.
	# ----------------------------------------------------------------------
	@classmethod
	def test_resource_hierarchy(cls):
		assert issubclass(a.File, a.FilesystemItem)
		assert issubclass(a.Directory, a.FilesystemItem)
		assert issubclass(a.Resource, a.Module)
		assert not issubclass(a.FilesystemItem, a.Resource)
		assert not issubclass(a.Directory, a.File)
		assert a.File.get_resource is a.Directory.get_resource
		assert not hasattr(a.Resource, 'subscribe')
		assert not hasattr(a.DataManager, 'unsubscribe')
		assert not issubclass(a.Stream, a.File)
		assert not issubclass(a.Stream, a.Resource)
		assert a.Log.get_resource is a.File.get_resource
		assert issubclass(a.Log, a.File)
		assert not hasattr(a, 'FilesystemResource')
		assert not hasattr(a, 'resources')
		assert hasattr(a.File, 'load')

	# Subscribe once, deliver a targeted initial mapping and release idempotently.
	# ----------------------------------------------------------------------
	@classmethod
	def test_resource_lifecycle(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.lifecycle')
			directory.save('one.txt', 'one')
			path     = directory.join('one.txt')
			resource = a.Resource([path, path])
			callback = Mock()

			assert resource.observed_ids == {path}
			assert resource.callback is None
			cls._publish((Change.modified, path))
			callback.assert_not_called()

			cls._observe(resource, callback)

			try:
				callback.assert_called_once_with({path: a.DataManager.ADDED})

				cls._publish((Change.modified, path))
				assert callback.call_args.args == ({path: a.DataManager.CHANGED},)
				assert resource.observed_ids == {path}
			finally:
				cls._release(resource)
				cls._release(resource)

			a.DataManager.get_thread().run(a.sleep, 0).get_result(timeout=5)
			assert resource.callback is None
			callback.reset_mock()
			cls._publish((Change.modified, path))
			callback.assert_not_called()

	# Interpreter finalization must not reconfigure an abandoned observation worker.
	# ----------------------------------------------------------------------
	@classmethod
	def test_finalizing_retirement(cls):
		resource = a.Resource()
		cls._observe(resource, Mock())

		try:
			reference = next(key for key, (other, _) in a.DataManager._resources.copy().items()
				if other is resource)

			with patch('sys.is_finalizing', return_value=True):
				a.DataManager._retire_stream(reference)

			assert reference in a.DataManager._resources
			assert resource.callback is not None
		finally:
			cls._release(resource)

		a.DataManager.get_thread().run(a.sleep, 0).get_result(timeout=5)
		assert resource.callback is None

	# Collect a live Stream inside both admission and observation critical sections.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _verify_deferred_retirement():
		resource = a.Resource()
		stream = a.stream(resource, values=False)
		worker_thread = a.DataManager.get_thread()
		with worker_thread._lock, a.DataManager._lock:
			reference = next(key for key in a.DataManager._resources if key() is stream)
			cycle = [stream]
			cycle.append(cycle)
			del stream, cycle
			gc.collect()
			assert reference() is None
			assert reference in a.DataManager._resources
			assert resource.callback is not None

		await worker_thread.run(a.sleep, 0)
		assert reference not in a.DataManager._resources
		assert resource.callback is None

	@classmethod
	def test_deferred_retirement(cls):
		worker_thread = a.Thread()
		worker_thread.start()
		try:
			worker_thread.run(cls._verify_deferred_retirement).get_result(timeout=10)
		finally:
			worker_thread.stop()

	# An empty observation may be subscribed and later explicitly released.
	# ----------------------------------------------------------------------
	@classmethod
	def test_empty_resource(cls):
		resource = a.Resource()
		callback = Mock()

		cls._observe(resource, callback)

		try:
			assert resource.callback is not None
			callback.assert_not_called()
		finally:
			cls._release(resource)

		a.DataManager.get_thread().run(a.sleep, 0).get_result(timeout=5)
		assert resource.callback is None

	# Independent Resources sharing a path do not share subscription lifetime.
	# ----------------------------------------------------------------------
	@classmethod
	def test_shared_identity(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.shared')
			directory.save('one.txt', 'one')
			path   = directory.join('one.txt')
			first  = Mock()
			second = Mock()
			left   = a.Resource({path})
			right  = a.Resource({path})

			cls._observe(left, first)
			cls._observe(right, second)

			try:
				first.assert_called_once_with({path: a.DataManager.ADDED})
				second.assert_called_once_with({path: a.DataManager.ADDED})
				cls._release(left)
				cls._publish((Change.modified, path))
				first.assert_called_once_with({path: a.DataManager.ADDED})
				assert second.call_args.args == ({path: a.DataManager.CHANGED},)
			finally:
				cls._release(left)
				cls._release(right)

	# Preserve current explicit reads without changing cached namespace values.
	# ----------------------------------------------------------------------
	@classmethod
	def test_explicit_reads(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.read')
			directory.save('notes.json', {'value': 1})
			carrier = next(iter(directory))
			cached  = directory.notes
			events  = []

			resource = cls._observe(carrier, events.append)

			try:
				assert resource.observed_ids == {carrier.get_path()}
				assert directory.notes is cached

				with open(carrier.get_path(), 'w') as file:
					file.write('{"value": 2}')

				cls._publish((Change.modified, carrier.get_path()))
				assert directory.notes is cached
				assert carrier.load() == {'value': 2}
				assert directory.load('notes.json') == {'value': 2}
			finally:
				cls._release(resource)

	# A directory admits new members but a file-only observation does not.
	# ----------------------------------------------------------------------
	@classmethod
	def test_directory_membership(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.members')
			nested    = directory.mkdir('nested')
			nested.save('one.txt', 'one')
			one       = nested.join('one.txt')
			two       = nested.join('two.txt')
			members   = []
			single    = []
			collection = cls._observe(directory, members.append)
			file       = a.Resource({one})
			cls._observe(file, single.append)

			try:
				assert collection.observed_ids == {directory.get_path(), nested.get_path(), one}
				assert members == [dict.fromkeys(collection.observed_ids, a.DataManager.ADDED)]
				nested.save('two.txt', 'two')
				cls._publish((Change.added, two))

				assert two in collection.observed_ids
				assert members[-1] == {two: a.DataManager.ADDED}
				assert single == [{one: a.DataManager.ADDED}]

				os.remove(two)
				cls._publish((Change.deleted, two))
				assert two not in collection.observed_ids
				assert members[-1] == {two: a.DataManager.REMOVED}
			finally:
				cls._release(collection)
				cls._release(file)

	# A directory remains observed after its last file disappears.
	# ----------------------------------------------------------------------
	@classmethod
	def test_empty_directory_membership(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.empty')
			events    = []
			resource  = cls._observe(directory, events.append)

			try:
				assert resource.observed_ids == {directory.get_path()}
				path = directory.join('one.txt')
				directory.save('one.txt', 'one')
				cls._publish((Change.added, path))
				os.remove(path)
				cls._publish((Change.deleted, path))
				assert resource.observed_ids == {directory.get_path()}
				assert resource.callback is not None

				directory.save('one.txt', 'two')
				cls._publish((Change.added, path))
				assert path in resource.observed_ids
			finally:
				cls._release(resource)

	# Empty membership retires physical observation, not a Resource Stream.
	# ----------------------------------------------------------------------
	@classmethod
	def test_terminal_removal(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.removal')
			directory.save('one.txt', 'one')
			path     = directory.join('one.txt')
			events   = []
			resource = a.Resource({path})
			cls._observe(resource, events.append)

			try:
				os.remove(path)
				cls._publish((Change.deleted, path))

				assert events[-1] == {path: a.DataManager.REMOVED}
				assert not resource.observed_ids
				assert resource.callback is not None

				directory.save('one.txt', 'again')
				cls._publish((Change.added, path))
				assert len(events) == 2

				resource.update_ids({path})
				cls._flush()
				assert events[-1] == {path: a.DataManager.ADDED}
				cls._publish((Change.modified, path))
				assert events[-1] == {path: a.DataManager.CHANGED}
			finally:
				cls._release(resource)

	# An ancestor deletion removes only that subtree, not unrelated dependencies.
	# ----------------------------------------------------------------------
	@classmethod
	def test_subtree_removal(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.subtree')
			left      = directory.mkdir('left')
			right     = directory.mkdir('right')
			left.save('one.txt', 'one')
			right.save('two.txt', 'two')
			removed = {left.get_path(), left.join('one.txt')}
			kept    = {right.get_path(), right.join('two.txt')}
			events  = []
			resource = a.Resource(removed | kept)
			cls._observe(resource, events.append)

			try:
				shutil.rmtree(left.get_path())
				cls._publish((Change.deleted, left.get_path()))
				assert resource.observed_ids == kept
				assert events[-1] == dict.fromkeys(removed, a.DataManager.REMOVED)
				assert resource.callback is not None
			finally:
				cls._release(resource)

	# Resolve delayed deletion against the current filesystem, including descendants.
	# ----------------------------------------------------------------------
	@classmethod
	def test_recreated_subtree(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.recreated')
			nested    = directory.mkdir('controllers')
			nested.save('kept.txt', 'old')
			nested.save('removed.txt', 'old')
			path    = nested.get_path()
			kept    = nested.join('kept.txt')
			removed = nested.join('removed.txt')
			events  = []

			with patch.object(a.services.FileManager, '_observe_paths', return_value=None):
				resource = a.Resource({path, kept, removed})
				cls._observe(resource, events.append)

				try:
					shutil.rmtree(path)
					os.mkdir(path)
					nested.save('kept.txt', 'new')

					cls._publish((Change.deleted, path), (Change.added, path), (Change.added, kept))

					assert resource.observed_ids == {path, kept}
					assert resource.callback is not None
					assert events[-1] == {
						path    : a.DataManager.CHANGED,
						kept    : a.DataManager.CHANGED,
						removed : a.DataManager.REMOVED
					}

					nested.save('new.txt', 'new')
					new = nested.join('new.txt')
					cls._publish((Change.deleted, new), (Change.added, new))
					assert events[-1] == {new: a.DataManager.ADDED}
					assert new in resource.observed_ids

					shutil.rmtree(path)
					cls._publish((Change.deleted, path))
					assert events[-1] == dict.fromkeys((path, kept, new), a.DataManager.REMOVED)
					assert not resource.observed_ids
					assert resource.callback is not None
				finally:
					cls._release(resource)

	# Match paths canonically without mistaking a sibling prefix for a descendant.
	# ----------------------------------------------------------------------
	@classmethod
	def test_canonical_paths(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.canonical')
			left      = directory.mkdir('left')
			right     = directory.mkdir('leftover')
			left.save('one.txt', 'one')
			right.save('two.txt', 'two')
			alias = directory.join('alias')
			os.symlink(left.get_path(), alias)
			events   = []
			resource = cls._observe(left, events.append)

			try:
				cls._publish((Change.modified, os.path.join(alias, 'one.txt')))
				assert events[-1] == {left.join('one.txt'): a.DataManager.CHANGED}
				cls._publish((Change.added, right.join('two.txt')))
				assert len(events) == 2
			finally:
				cls._release(resource)

	# Replace observed dependencies without replacing the subscribed Resource.
	# ----------------------------------------------------------------------
	@classmethod
	def test_dependency_replacement(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.replace')
			directory.save('one.txt', 'one')
			directory.save('two.txt', 'two')
			one = directory.join('one.txt')
			two = directory.join('two.txt')

			with a.services.Tracker.track_reads() as resource:
				assert directory.load('one.txt') == 'one'

			events = []
			cls._observe(resource, events.append)

			try:
				with a.services.Tracker.track_reads(resource) as same:
					assert same is resource
					assert directory.load('two.txt') == 'two'
					cls._publish((Change.modified, one))
					cls._publish((Change.modified, two))
					assert events == [{one: a.DataManager.ADDED}, {one: a.DataManager.CHANGED}]

				cls._flush()
				assert resource.observed_ids == {two}
				assert events == [
					{one: a.DataManager.ADDED},
					{one: a.DataManager.CHANGED},
					{two: a.DataManager.ADDED}
				]
				cls._publish((Change.modified, one))
				assert len(events) == 3
				cls._publish((Change.modified, two))
				assert events[-1] == {two: a.DataManager.CHANGED}

				with a.services.Tracker.track_reads(resource):
					assert directory.load('two.txt') == 'two'

				cls._flush()
				assert len(events) == 4

				with a.services.Tracker.track_reads(resource):
					assert True

				assert resource.observed_ids == set()
				assert resource.callback is not None
			finally:
				cls._release(resource)

	# Exercise real watchfiles changes and shared watcher cancellation.
	# ----------------------------------------------------------------------
	@classmethod
	def test_real_watchfiles_delivery(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.native')
			directory.save('one.txt', 'one')
			path   = directory.join('one.txt')
			first  = Queue()
			second = Queue()
			left   = a.Resource({path})
			right  = a.Resource({path})
			cls._observe(left, first.put)
			cls._observe(right, second.put)

			try:
				assert first.get(timeout=2) == {path: a.DataManager.ADDED}
				assert second.get(timeout=2) == {path: a.DataManager.ADDED}
				sleep(0.5)
				directory.save('one.txt', 'two')
				assert first.get(timeout=5) == {path: a.DataManager.CHANGED}
				assert second.get(timeout=5) == {path: a.DataManager.CHANGED}

				print('WATCH TRACE', path, 'before release', first.qsize(), second.qsize(), flush=True)
				cls._release(left)
				print('WATCH TRACE', path, 'after release', first.qsize(), second.qsize(), flush=True)
				directory.save('one.txt', 'three')
				print('WATCH TRACE', path, 'after write', first.qsize(), second.qsize(), flush=True)
				assert second.get(timeout=5) == {path: a.DataManager.CHANGED}
				print('WATCH TRACE', path, 'before empty assertion', first.qsize(), flush=True)
				assert first.empty(), first.get_nowait()
			finally:
				cls._release(left)
				cls._release(right)

	# Deliver a removal when the root disappears before its watcher starts.
	# ----------------------------------------------------------------------
	@classmethod
	def test_removed_before_watcher_start(cls):
		with tempfile.TemporaryDirectory() as root:
			path = os.path.realpath(os.path.join(root, 'one.txt'))

			with open(path, 'w') as file:
				file.write('one')

			resource = a.Resource({path})
			events   = Queue()
			release  = Event()
			manager  = a.services.FileManager

			manager.get_thread().run(release.wait, 5)

			try:
				try:
					cls._observe(resource, events.put)
					assert events.get(timeout=2) == {path: a.DataManager.ADDED}
					shutil.rmtree(root)
				finally:
					release.set()

				assert events.get(timeout=5) == {path: a.DataManager.REMOVED}
				assert resource.observed_ids == set()
				assert resource.callback is not None
			finally:
				cls._release(resource)

	# Replace a queued watcher without allowing it to retire its successor.
	# ----------------------------------------------------------------------
	@classmethod
	def test_queued_watcher_replacement(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.watcher_replacement')
			directory.save('one.txt', 'one')
			path    = directory.join('one.txt')
			first   = Queue()
			second  = Queue()
			left    = a.Resource({path})
			right   = a.Resource({path})
			release = Event()
			manager = a.services.FileManager

			manager.get_thread().run(release.wait, 5)

			try:
				try:
					cls._observe(left, first.put)
					assert first.get(timeout=2) == {path: a.DataManager.ADDED}
					cls._release(left)
					cls._observe(right, second.put)
					assert second.get(timeout=2) == {path: a.DataManager.ADDED}
				finally:
					release.set()

				sleep(0.5)
				directory.save('one.txt', 'two')
				assert second.get(timeout=5) == {path: a.DataManager.CHANGED}
				assert first.empty()
			finally:
				cls._release(left)
				cls._release(right)

	# Isolate failed callbacks without interrupting other observations or membership.
	# ----------------------------------------------------------------------
	@classmethod
	def test_callback_failure_isolation(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'test.callback.failure')
			directory.save('one.txt', 'one')
			path   = directory.join('one.txt')
			first  = Mock(side_effect=RuntimeError('subscriber failed'))
			second = Mock()
			left   = a.Resource({path})
			right  = a.Resource({path})

			try:
				cls._observe(left, first)
				cls._observe(right, second)

				first.assert_called_once_with({path: a.DataManager.ADDED})
				second.assert_called_once_with({path: a.DataManager.ADDED})

				cls._publish((Change.modified, path))
				assert first.call_count == 1
				assert second.call_args.args == ({path: a.DataManager.CHANGED},)

				os.remove(path)
				cls._publish((Change.deleted, path))

				assert second.call_args.args == ({path: a.DataManager.REMOVED},)
				assert right.observed_ids == set()
				assert right.callback is not None
			finally:
				cls._release(left)
				cls._release(right)
