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
import os
import tempfile

from collections.abc    import AsyncIterable
from concurrent.futures import ThreadPoolExecutor
from contextlib        import aclosing
from queue import Queue
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch

from watchfiles import Change

from almasi import a


class TestStreamResource(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Verify independent iteration, appended bytes and cancellation while idle.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _read_async(stream):
		assert isinstance(stream, AsyncIterable)
		stream.write(b'abc', append=True)

		async with aclosing(aiter(stream)) as first, aclosing(aiter(stream)) as second:
			assert await asyncio.wait_for(anext(first), 5) == b'abc'
			assert await asyncio.wait_for(anext(second), 5) == b'abc'

			pending = asyncio.create_task(anext(first))

			try:
				await asyncio.sleep(0)
				assert not pending.done()
				stream.write(b'def', append=True)
				assert await asyncio.wait_for(pending, 5) == b'def'
				assert await asyncio.wait_for(anext(second), 5) == b'def'
			finally:
				if not pending.done():
					pending.cancel()
					await asyncio.gather(pending, return_exceptions=True)

			source = first.ag_frame.f_locals['source']

			with patch.object(source, 'read', wraps=source.read) as read:
				for _ in range(100):
					a.services.FileManager.receive_updates({(Change.modified, stream.get_path())})

				await asyncio.sleep(0)
				pending = asyncio.create_task(anext(first))

				try:
					await asyncio.sleep(0)
					assert not pending.done()
					assert read.call_count == 1
				finally:
					pending.cancel()
					await asyncio.gather(pending, return_exceptions=True)

			assert pending.cancelled()
			assert first.ag_frame is None

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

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
			stream.write(b'abc', append=True)
			directory.data.write(b'def', append=True)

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
				stream.write(123, append=True)

			assert stream.read(binary=True) == b''

	# Retain the actual file independently of its Python carrier.
	# ----------------------------------------------------------------------
	@classmethod
	def test_file_lifetime(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'stream_test')
			stream    = directory.touch('data.stream')
			path      = stream.get_path()
			stream.write(b'abc', append=True)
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
			first  = stream.subscribe(left.put)
			second = stream.subscribe(right.put)
			path   = stream.get_path()

			try:
				assert left.get(timeout=2) == right.get(timeout=2) == {path: a.DataManager.ADDED}
				sleep(0.5)
				stream.write(b'abc', append=True)

				for events in (left, right):
					deadline = monotonic() + 5
					while events.get(timeout=max(0, deadline - monotonic())) != {path: a.DataManager.CHANGED}:
						assert monotonic() <= deadline

				first.unsubscribe()
				stream.write(b'def', append=True)
				assert right.get(timeout=5) == {path: a.DataManager.CHANGED}
				assert stream.read(binary=True) == b'abcdef'
			finally:
				first.unsubscribe()
				second.unsubscribe()

	# Read concurrently without sharing a mutable file cursor.
	# ----------------------------------------------------------------------
	@classmethod
	def test_concurrent_ranges(cls):
		with tempfile.TemporaryDirectory() as root:
			stream = a.Directory(a, root, 'stream_test').touch('data.stream')
			data   = bytes(range(256)) * 4096
			stream.write(data, append=True)

			with ThreadPoolExecutor(max_workers=3) as pool:
				futures = [pool.submit(stream.read, True, 1, 1024) for _ in range(30)]
				stream.write(data, append=True)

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
			stream.write(b'abc', append=True)
			assert other.read(binary=True, position=0, length=3) == b'abc'
			other.write(b'def', append=True)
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
			stream.write(b'old', append=True)
			assert stream.read(binary=True) == b'old'

			with open(directory.join('replacement'), 'wb') as file:
				file.write(b'new')

			os.replace(directory.join('replacement'), stream.get_path())
			directory.invalidate('data.stream')
			assert stream.read(binary=True) == b'new'
			stream.write(b'!', append=True)
			assert directory.data.read(binary=True) == b'new!'
