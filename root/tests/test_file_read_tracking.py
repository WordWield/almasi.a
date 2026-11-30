# ==============================================================================
# TEST FILE READ TRACKING
# ==============================================================================
# PURPOSE:
# Verify real file dependencies through the complete Tracker lifecycle.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Native integration checks for file read tracking.
# Delegates: File access, instrumentation and ID collection to Core.
# ==============================================================================

import asyncio
import tempfile
import threading

from concurrent.futures import ThreadPoolExecutor
from unittest.mock      import Mock, patch

from almasi import a


class TestFileReadTracking(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Collect one warmed binding while another thread has an overlapping scope.
	# ----------------------------------------------------------------------
	@classmethod
	def _track_thread(cls, directory, name, barrier):
		with a.services.Tracker.track_reads() as resource:
			barrier.wait(timeout=5)
			assert getattr(directory, name) == name
			barrier.wait(timeout=5)

		return resource.observed_ids

	# Collect one warmed binding while another async task has its own scope.
	# ----------------------------------------------------------------------
	@classmethod
	async def _track_task(cls, directory, name):
		with a.services.Tracker.track_reads() as resource:
			await asyncio.sleep(0)
			assert getattr(directory, name) == name
			await asyncio.sleep(0)

		return resource.observed_ids

	# Read in an untracked task while sibling scopes are active.
	# ----------------------------------------------------------------------
	@classmethod
	async def _read_untracked_task(cls, directory):
		await asyncio.sleep(0)
		assert directory.untracked == 'untracked'

	# Run overlapping task scopes without sharing their dependency collections.
	# ----------------------------------------------------------------------
	@classmethod
	async def _check_tasks(cls, directory):
		left, right, _ = await asyncio.gather(
			cls._track_task(directory, 'left'),
			cls._track_task(directory, 'right'),
			cls._read_untracked_task(directory)
		)

		assert left == {directory.join('left.json')}
		assert right == {directory.join('right.json')}

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Deduplicate warm, cold, null and explicit reads without recording directories.
	# ----------------------------------------------------------------------
	@classmethod
	def test_file_dependencies(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'tracking.files')
			nested    = directory.mkdir('nested')

			nested.write('warm.json', {'version': 1})
			nested.write('cold.json', None)
			nested.write('explicit.txt', 'explicit')
			nested.write('unused.json', 1)

			cached   = nested.warm
			expected = {nested.join(name) for name in ('warm.json', 'cold.json', 'explicit.txt')}

			with a.services.Tracker.track_reads() as resource:
				assert directory.nested.warm is cached
				assert directory.nested.warm is cached
				assert directory.nested.cold is None
				assert directory.nested.cold is None
				assert nested.read('explicit.txt') == 'explicit'

			assert resource.observed_ids == expected
			assert resource.callback is None
			assert nested.warm is cached
			assert 'warm' not in vars(type(nested))
			assert 'cold' not in vars(type(nested))

	# Replace dependencies after recomputation without losing the Resource identity.
	# ----------------------------------------------------------------------
	@classmethod
	def test_dependency_replacement(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'tracking.replace')

			directory.write('first.json', 1)
			directory.write('second.json', 2)

			with a.services.Tracker.track_reads() as resource:
				assert directory.first == 1

			assert resource.observed_ids == {directory.join('first.json')}

			with a.services.Tracker.track_reads(resource) as replacement:
				assert replacement is resource
				assert directory.second == 2

			assert resource.observed_ids == {directory.join('second.json')}

	# Retain prior dependencies and restore native methods on an exceptional exit.
	# ----------------------------------------------------------------------
	@classmethod
	def test_exception_restores_native_reads(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'tracking.exception')
			original  = (type(a).__getattr__, a.Directory.__getattr__, a.File.read)

			directory.write('failed.json', 1)
			assert directory.failed == 1

			resource = a.Resource({'previous'})

			try:
				with a.services.Tracker.track_reads(resource):
					assert directory.failed == 1
					assert isinstance(vars(type(directory))['failed'], property)
					raise RuntimeError('aborted computation')
			except RuntimeError as error:
				assert str(error) == 'aborted computation'
			else:
				assert False, 'Expected the computation to fail'

			assert resource.observed_ids == {'previous'}
			assert original == (type(a).__getattr__, a.Directory.__getattr__, a.File.read)
			assert 'failed' not in vars(type(directory))

	# Include inner reads in the enclosing scope and retain active instrumentation.
	# ----------------------------------------------------------------------
	@classmethod
	def test_nested_scopes(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'tracking.nested')

			directory.write('outer.json', 1)
			directory.write('inner.json', 2)

			tracker = a.services.Tracker

			with tracker.track_reads() as outer:
				assert directory.outer == 1

				with tracker.track_reads() as inner:
					assert directory.inner == 2

				assert inner.observed_ids == {directory.join('inner.json')}
				assert isinstance(vars(type(directory))['outer'], property)
				assert directory.outer == 1

			assert outer.observed_ids == {directory.join('outer.json'), directory.join('inner.json')}
			assert 'outer' not in vars(type(directory))
			assert 'inner' not in vars(type(directory))

	# Keep concurrent thread scopes separate and ignore unrelated reads.
	# ----------------------------------------------------------------------
	@classmethod
	def test_thread_isolation(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'tracking.threads')

			for name in ('left', 'right', 'untracked'):
				directory.write(name + '.json', name)
				assert getattr(directory, name) == name

			barrier = threading.Barrier(3)

			with ThreadPoolExecutor(max_workers=2) as executor:
				left  = executor.submit(cls._track_thread, directory, 'left',  barrier)
				right = executor.submit(cls._track_thread, directory, 'right', barrier)

				barrier.wait(timeout=5)
				assert directory.untracked == 'untracked'
				barrier.wait(timeout=5)

				assert left.result(timeout=5) == {directory.join('left.json')}
				assert right.result(timeout=5) == {directory.join('right.json')}

			assert 'left' not in vars(type(directory))
			assert 'right' not in vars(type(directory))

	# Keep overlapping asyncio task scopes separate on the same thread.
	# ----------------------------------------------------------------------
	@classmethod
	def test_async_task_isolation(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'tracking.tasks')

			for name in ('left', 'right', 'untracked'):
				directory.write(name + '.json', name)
				assert getattr(directory, name) == name

			asyncio.run(cls._check_tasks(directory))

			assert 'left' not in vars(type(directory))
			assert 'right' not in vars(type(directory))

	# Preserve batch contents at submission and deduplicate mixed IDs on exit.
	# ----------------------------------------------------------------------
	@classmethod
	def test_recording_batches(cls):
		tracker = a.services.Tracker
		batch   = [1, 'file', 1]

		with tracker.track_reads() as reads:
			tracker._record_reads(batch)
			batch[:] = [2]
			tracker._record_reads(None)
			tracker._record_reads('file')

			with tracker.track_writes() as writes:
				tracker._record_writes({3, 4})
				tracker._record_writes(3)
				tracker._record_writes(None)
				tracker._record_reads(5)

			assert writes.observed_ids == {3, 4}

		assert reads.observed_ids == {1, 'file', 5}

	# Undo successful source installation when a later source rejects tracking.
	# ----------------------------------------------------------------------
	@classmethod
	def test_failed_tracking_start(cls):
		manager  = a.services.FileManager
		failure  = Mock()
		original = (type(a).__getattr__, a.Directory.__getattr__, a.File.read)

		failure._start_read_tracking.side_effect = RuntimeError('failed start')

		with patch.object(a.DataManager, '__subclasses__', return_value=[type(manager), Mock(return_value=failure)]):
			try:
				with a.services.Tracker.track_reads():
					assert False, 'Tracking must not enter after failed startup'
			except RuntimeError as error:
				assert str(error) == 'failed start'

		assert original == (type(a).__getattr__, a.Directory.__getattr__, a.File.read)
		failure._end_read_tracking.assert_not_called()

	# Release the real file installer even if another source's cleanup fails.
	# ----------------------------------------------------------------------
	@classmethod
	def test_failed_tracking_end(cls):
		manager  = a.services.FileManager
		failure  = Mock()
		original = (type(a).__getattr__, a.Directory.__getattr__, a.File.read)

		failure._end_read_tracking.side_effect = RuntimeError('failed end')

		with patch.object(a.DataManager, '__subclasses__', return_value=[type(manager), Mock(return_value=failure)]):
			try:
				with a.services.Tracker.track_reads():
					assert a.File.read is not original[2]
			except RuntimeError as error:
				assert str(error) == 'failed end'

		assert original == (type(a).__getattr__, a.Directory.__getattr__, a.File.read)
		failure._end_read_tracking.assert_called_once_with()
