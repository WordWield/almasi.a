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

import os
import tempfile

from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from time import monotonic, sleep
from unittest import TestCase

from almasi import a


class TestStreamResource(a.Tester):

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
			assert stream.read() == b''
			stream.write(b'abc')
			directory.data.write(b'def')

			assert stream.read() == b'abcdef'
			assert stream.read(2, 3) == b'cde'
			assert stream.read(100) == b''
			assert directory.read('data.stream', binary=True) == b'abcdef'
			assert directory.load('data.stream') == b'abcdef'
			assert directory.touch('data.stream').read() == b'abcdef'
			assert isinstance(directory.data, a.Stream)

	# Reject malformed coordinates and nonbinary writes.
	# ----------------------------------------------------------------------
	@classmethod
	def test_invalid_ranges(cls):
		with tempfile.TemporaryDirectory() as root:
			stream = a.Directory(a, root, 'stream_test').touch('data.stream')

			for position, length in ((-1, None), (0, -1), ('1', None), (True, None), (0, 1.5)):
				with TestCase().assertRaises(ValueError):
					stream.read(position, length)

			with TestCase().assertRaises(TypeError):
				stream.write('not bytes')

			assert stream.read() == b''

	# Retain the actual file independently of its Python carrier.
	# ----------------------------------------------------------------------
	@classmethod
	def test_file_lifetime(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'stream_test')
			stream    = directory.touch('data.stream')
			path      = stream.get_path()
			stream.write(b'abc')
			del stream
			assert os.path.isfile(path)
			assert a.Directory(a, root, 'reopened').data.read() == b'abc'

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
				stream.write(b'abc')

				for events in (left, right):
					deadline = monotonic() + 5
					while events.get(timeout=max(0, deadline - monotonic())) != {path: a.DataManager.CHANGED}:
						assert monotonic() <= deadline

				first.unsubscribe()
				stream.write(b'def')
				assert right.get(timeout=5) == {path: a.DataManager.CHANGED}
				assert stream.read() == b'abcdef'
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
			stream.write(data)

			with ThreadPoolExecutor(max_workers=3) as pool:
				futures = [pool.submit(stream.read, 1, 1024) for _ in range(30)]
				stream.write(data)

				for future in futures:
					assert future.result() == data[1:1025]

			assert stream.read(len(data)) == data

	# Observe writes from separate carriers without stale buffered reads.
	# ----------------------------------------------------------------------
	@classmethod
	def test_independent_carriers(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'stream_test')
			stream    = directory.touch('data.stream')
			other     = a.Directory(a, root, 'reopened').data
			stream.write(b'abc')
			assert other.read(0, 3) == b'abc'
			other.write(b'def')
			assert stream.read() == b'abcdef'
			assert other.read(0, 6) == b'abcdef'

			with open(stream.get_path(), 'r+b') as file:
				file.write(b'xyz')

			assert other.read(0, 3) == b'xyz'
			assert stream.read() == b'xyzdef'

	# Reopen a retained carrier after native invalidation of its file identity.
	# ----------------------------------------------------------------------
	@classmethod
	def test_invalidation(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'stream_test')
			stream    = directory.touch('data.stream')
			stream.write(b'old')
			assert stream.read() == b'old'

			with open(directory.join('replacement'), 'wb') as file:
				file.write(b'new')

			os.replace(directory.join('replacement'), stream.get_path())
			directory.invalidate('data.stream')
			assert stream.read() == b'new'
			stream.write(b'!')
			assert directory.data.read() == b'new!'
