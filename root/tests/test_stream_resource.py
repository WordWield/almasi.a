# ==============================================================================
# TEST STREAM RESOURCE
# ==============================================================================
# PURPOSE:
# Verify named binary files, independent reads and real subscriptions.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Integration assertions for the native contract.
# Delegates: Storage and notification delivery to Core.
# ==============================================================================

import asyncio
import gc
import os
import tempfile

from concurrent.futures import ThreadPoolExecutor
from contextlib        import aclosing
from queue import Queue
from time import monotonic, sleep
from unittest import TestCase
from weakref import ref

from almasi import a


class TestStreamResource(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Verify independent streams, appended bytes and retirement of each consumer.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _read_async(file):
		file.append(b'abc', binary=True)
		left  = a.stream(file)
		right = a.stream(file)

		assert isinstance(left, a.Stream)
		assert not hasattr(file, '__aiter__')

		async with aclosing(aiter(left)) as first, aclosing(aiter(right)) as second:
			assert await asyncio.wait_for(anext(first), 5) == b'abc'
			assert await asyncio.wait_for(anext(second), 5) == b'abc'

			# Native watcher registration is asynchronous.
			await asyncio.sleep(0.5)
			file.append(b'def', binary=True)
			assert await asyncio.wait_for(anext(first), 5) == b'def'
			assert await asyncio.wait_for(anext(second), 5) == b'def'

			await first.aclose()
			reference = next(key for key in a.DataManager._resources if key() is left)
			del left

			assert reference() is None
			await a.DataManager.get_thread().run(a.sleep, 0)
			assert reference not in a.DataManager._resources
			assert not hasattr(a.DataManager, 'unsubscribe')

			file.append(b'ghi', binary=True)
			assert await asyncio.wait_for(anext(second), 5) == b'ghi'

			pending = asyncio.create_task(anext(second))
			await asyncio.sleep(0)
			assert not pending.done()
			pending.cancel()
			await asyncio.gather(pending, return_exceptions=True)
			assert pending.cancelled()
			del pending

		reference = ref(right)
		del right
		await asyncio.sleep(0)
		gc.collect()
		assert reference() is None

	# Verify both one-shot representations and the ordinary change stream.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _read_modes(file):
		file.append(b'abc', binary=True)
		assert [value async for value in a.stream(file, once=True)] == [b'abc']

		initial = {file.get_path(): a.DataManager.ADDED}
		assert [value async for value in a.stream(file, once=True, values=False)] == [initial]

		stream = a.stream(file, values=False)

		async with aclosing(aiter(stream)) as iterator:
			assert await asyncio.wait_for(anext(iterator), 5) == initial
			await asyncio.sleep(0.5)
			file.append(b'def', binary=True)
			assert await asyncio.wait_for(anext(iterator), 5) == {file.get_path(): a.DataManager.CHANGED}

			async with aclosing(aiter(a.stream(file))) as values:
				assert await asyncio.wait_for(anext(values), 5) == b'abcdef'
				os.remove(file.get_path())
				# A preceding native change may still be queued when the file is removed.
				async with asyncio.timeout(5):
					changes = await anext(iterator)
					while changes == {file.get_path(): a.DataManager.CHANGED}:
						changes = await anext(iterator)

				assert changes == {file.get_path(): a.DataManager.REMOVED}, changes

				for consumer in (iterator, values):
					with TestCase().assertRaises(StopAsyncIteration):
						await asyncio.wait_for(anext(consumer), 5)

	# Keep one Resource's independent consumers alive through empty membership.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _read_resource(file):
		path     = file.get_path()
		resource = a.Resource()
		initial  = {path: a.DataManager.ADDED}

		with TestCase().assertRaises(TypeError):
			a.stream(resource)

		assert [changes async for changes in a.stream(resource, once=True, values=False)] == []

		left  = a.stream(resource, values=False)
		right = a.stream(resource, values=False)

		async with aclosing(aiter(left)) as first, aclosing(aiter(right)) as second:
			resource.update_ids({path})
			assert await asyncio.wait_for(anext(first), 5) == initial
			assert await asyncio.wait_for(anext(second), 5) == initial

			resource.update_ids(set())
			assert not resource.observed_ids
			resource.update_ids({path})
			assert await asyncio.wait_for(anext(first), 5) == initial
			assert await asyncio.wait_for(anext(second), 5) == initial

		assert [changes async for changes in a.stream(resource, once=True, values=False)] == [initial]

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Verify finite and continuing observation of an explicitly owned Resource.
	# ----------------------------------------------------------------------
	@classmethod
	def test_resource_streams(cls):
		with tempfile.TemporaryDirectory() as root:
			file = a.Directory(a, root, 'resource_stream_test').touch('data.stream')
			asyncio.run(cls._read_resource(file))

	# Read independent ranges from one persistent physical file.
	# ----------------------------------------------------------------------
	@classmethod
	def test_ranges(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'stream_test')
			stream    = directory.touch('data.stream')

			assert isinstance(stream, a.File)
			assert not isinstance(stream, a.Resource)
			assert stream.read(binary=True) == b''
			stream.append(b'abc', binary=True)
			directory.data.append(b'def', binary=True)

			assert stream.read(binary=True) == b'abcdef'
			assert stream.read(binary=True, position=2, length=3) == b'cde'
			assert stream.read(binary=True, position=100) == b''
			assert directory.read('data.stream', binary=True) == b'abcdef'
			assert directory.load('data.stream') == b'abcdef'
			assert directory.touch('data.stream').read(binary=True) == b'abcdef'
			assert isinstance(directory.data, a.File)

	# Follow a real native stream through the standard asynchronous protocol.
	# ----------------------------------------------------------------------
	@classmethod
	def test_async_iteration(cls):
		with tempfile.TemporaryDirectory() as root:
			stream = a.Directory(a, root, 'stream_test').touch('data.stream')
			asyncio.run(cls._read_async(stream))
			stream.invalidate()

	# Verify initial bytes, finite exhaustion and live change delivery.
	# ----------------------------------------------------------------------
	@classmethod
	def test_stream_modes(cls):
		with tempfile.TemporaryDirectory() as root:
			file = a.Directory(a, root, 'stream_test').touch('data.stream')
			asyncio.run(cls._read_modes(file))

	# Verify positional replacement, suffix preservation and native EOF writes.
	# ----------------------------------------------------------------------
	@classmethod
	def test_writes(cls):
		with tempfile.TemporaryDirectory() as root:
			file = a.Directory(a, root, 'stream_test').touch('data.stream')
			file.write(b'abcdef', binary=True)
			file.write(b'XY', binary=True, position=2, truncate=False)
			assert file.read(binary=True) == b'abXYef'
			file.write(b'Z', binary=True, position=3)
			assert file.read(binary=True) == b'abXZ'
			file.append(b'!', binary=True)
			file.write(b'?', binary=True, position=None)
			assert file.read(binary=True) == b'abXZ!?'
			file.write('éa')
			file.write('x', position=2, truncate=False)
			assert file.read() == 'éx'
			file.write('')
			assert file.read() == ''

	# Reject malformed coordinates and invalid content.
	# ----------------------------------------------------------------------
	@classmethod
	def test_invalid_ranges(cls):
		with tempfile.TemporaryDirectory() as root:
			stream = a.Directory(a, root, 'stream_test').touch('data.stream')

			for position, length in ((-1, None), (0, -1), ('1', None), (True, None), (0, 1.5)):
				with TestCase().assertRaises(ValueError):
					stream.read(binary=True, position=position, length=length)

			with TestCase().assertRaises(TypeError):
				stream.append(123)

			assert stream.read(binary=True) == b''

	# Retain the actual file independently of its Python carrier.
	# ----------------------------------------------------------------------
	@classmethod
	def test_file_lifetime(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'stream_test')
			stream    = directory.touch('data.stream')
			path      = stream.get_path()
			stream.append(b'abc', binary=True)
			del stream
			assert os.path.isfile(path)
			assert a.Directory(a, root, 'reopened').data.read(binary=True) == b'abc'

	# Verify two independent subscriptions on the same physical file.
	# ----------------------------------------------------------------------
	@classmethod
	def test_subscriptions(cls):
		a.start()
		with tempfile.TemporaryDirectory() as root:
			stream = a.Directory(a, root, 'stream_test').touch('data.stream')
			left   = Queue()
			right  = Queue()
			first  = a.tests.TestResourceSubscriptions._observe(stream, left.put)
			second = a.tests.TestResourceSubscriptions._observe(stream, right.put)
			path   = stream.get_path()

			try:
				assert left.get(timeout=2) == right.get(timeout=2) == {path: a.DataManager.ADDED}
				sleep(0.5)
				stream.append(b'abc', binary=True)

				for events in (left, right):
					deadline = monotonic() + 5
					while events.get(timeout=max(0, deadline - monotonic())) != {path: a.DataManager.CHANGED}:
						assert monotonic() <= deadline

				a.tests.TestResourceSubscriptions._release(first)
				stream.append(b'def', binary=True)
				assert right.get(timeout=5) == {path: a.DataManager.CHANGED}
				assert stream.read(binary=True) == b'abcdef'
			finally:
				a.tests.TestResourceSubscriptions._release(first)
				a.tests.TestResourceSubscriptions._release(second)

	# Read concurrently without sharing a mutable file cursor.
	# ----------------------------------------------------------------------
	@classmethod
	def test_concurrent_ranges(cls):
		with tempfile.TemporaryDirectory() as root:
			stream = a.Directory(a, root, 'stream_test').touch('data.stream')
			data   = bytes(range(256)) * 4096
			stream.append(data, binary=True)

			with ThreadPoolExecutor(max_workers=3) as pool:
				futures = [pool.submit(stream.read, True, 1, 1024) for _ in range(30)]
				stream.append(data, binary=True)

				for future in futures:
					assert future.result() == data[1:1025]

			assert stream.read(binary=True, position=len(data)) == data

	# Observe writes from separate carriers without stale buffered reads.
	# ----------------------------------------------------------------------
	@classmethod
	def test_independent_carriers(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'stream_test')
			stream    = directory.touch('data.stream')
			other     = a.Directory(a, root, 'reopened').data
			stream.append(b'abc', binary=True)
			assert other.read(binary=True, position=0, length=3) == b'abc'
			other.append(b'def', binary=True)
			assert stream.read(binary=True) == b'abcdef'
			assert other.read(binary=True, position=0, length=6) == b'abcdef'

			with open(stream.get_path(), 'r+b') as file:
				file.write(b'xyz')

			assert other.read(binary=True, position=0, length=3) == b'xyz'
			assert stream.read(binary=True) == b'xyzdef'

	# Reopen a retained carrier after native invalidation of its file identity.
	# ----------------------------------------------------------------------
	@classmethod
	def test_invalidation(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'stream_test')
			stream    = directory.touch('data.stream')
			stream.append(b'old', binary=True)
			assert stream.read(binary=True) == b'old'

			with open(directory.join('replacement'), 'wb') as file:
				file.write(b'new')

			os.replace(directory.join('replacement'), stream.get_path())
			directory.invalidate('data.stream')
			assert stream.read(binary=True) == b'new'
			stream.append(b'!', binary=True)
			assert directory.data.read(binary=True) == b'new!'
