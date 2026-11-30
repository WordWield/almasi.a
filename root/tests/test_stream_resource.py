# ==============================================================================
# TEST STREAM RESOURCE
# ==============================================================================
# PURPOSE:
# Verify real temporary-file streams, independent readers and bounded history.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Assertions for the public stream and subscription contracts.
# Delegates: Storage and synchronization to Stream.
# ==============================================================================

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from functools          import partial
from unittest           import TestCase
from queue              import Queue
from threading          import Event
from time               import monotonic, sleep
from unittest.mock      import patch

from almasi import a


class TestStreamResource(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Read one independent range while another thread writes to the stream.
	# ----------------------------------------------------------------------
	@classmethod
	def _read_repeatedly(cls, resource, position, expected):
		for _ in range(100):
			assert resource.read(position, len(expected)) == expected

	# Record the state visible when a notification is delivered.
	# ----------------------------------------------------------------------
	@classmethod
	def _record(cls, resource, events, changed):
		events.put((changed, resource.read(), resource.closed))

	# Await a newly visible state, allowing repeated or coalesced change hints.
	# ----------------------------------------------------------------------
	@classmethod
	def _wait_for_state(cls, events, path, expected):
		deadline = monotonic() + 5
		state    = None

		while state != expected:
			changed, data, closed = events.get(timeout=max(0, deadline - monotonic()))
			assert changed == {path: a.DataManager.CHANGED}
			state = data, closed
			assert monotonic() <= deadline

	# Hold a live callback while the producer continues writing.
	# ----------------------------------------------------------------------
	@classmethod
	def _hold_notification(cls, resource, events, entered, release, changed):
		data = resource.read()
		events.put((changed, data, resource.closed))

		if data and not release.is_set():
			entered.set()
			assert release.wait(10)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Verify defaults, boundaries and independent readers of one real file.
	# ----------------------------------------------------------------------
	@classmethod
	def test_ranges(cls):
		resource = a.Stream()

		assert isinstance(resource, a.Resource)
		assert resource.read() == b''
		assert resource.start_position == resource.end_position == 0

		resource.write(b'abc')
		resource.write(b'def')

		assert resource.read() == b'abcdef'
		assert resource.read(position=2) == b'cdef'
		assert resource.read(length=2) == b'ab'
		assert resource.read(2, 3) == b'cde'
		assert resource.read(0, 0) == b''
		assert resource.read(6, 2) == b''
		assert resource.read(5, 8) == b'f'
		assert resource.read(100) == b''
		assert resource.read(2, 3) == b'cde'
		assert resource.start_position == 0
		assert resource.end_position == 6

	# Reject invalid coordinates, input types and retention limits.
	# ----------------------------------------------------------------------
	@classmethod
	def test_invalid_ranges(cls):
		resource = a.Stream()

		for position, length in ((-1, None), (0, -1), ('1', None), (True, None), (0, 1.5)):
			with TestCase().assertRaises(ValueError):
				resource.read(position, length)

		for max_bytes in (0, -1, True, 1.5):
			with TestCase().assertRaises(ValueError):
				a.Stream(max_bytes=max_bytes)

		with TestCase().assertRaises(TypeError):
			resource.write('not bytes')

		assert resource.end_position == 0

	# Share one physical stream identity through independent ordinary Resources.
	# ----------------------------------------------------------------------
	@classmethod
	def test_subscriptions(cls):
		a.start()
		resource = a.Stream()
		other    = a.Stream()
		observer = a.Resource(resource.observed_ids)
		events   = Queue()
		second   = Queue()
		isolated = Queue()
		path     = next(iter(resource.observed_ids))

		assert os.path.isfile(path)
		assert resource.observed_ids.isdisjoint(other.observed_ids)

		resource.subscribe(partial(cls._record, resource, events))
		observer.subscribe(partial(cls._record, resource, second))
		other.subscribe(partial(cls._record, other, isolated))

		try:
			assert events.get(timeout=2) == ({path: a.DataManager.ADDED}, b'', False)
			assert second.get(timeout=2) == ({path: a.DataManager.ADDED}, b'', False)
			other_path = next(iter(other.observed_ids))
			assert isolated.get(timeout=2) == ({other_path: a.DataManager.ADDED}, b'', False)

			# Native watcher registration is asynchronous.
			# ----------------------------------------------------------------------
			sleep(0.5)
			resource.write(b'a')

			cls._wait_for_state(events, path, (b'a', False))
			cls._wait_for_state(second, path, (b'a', False))

			resource.unsubscribe()
			resource.write(b'b')
			cls._wait_for_state(second, path, (b'ab', False))

			# Delayed native hints may refer to the initial file creation.
			# Neither an independent stream nor a canceled callback may
			# observe the new bytes through an unrelated registration.
			# ------------------------------------------------------------------
			while not isolated.empty():
				assert isolated.get_nowait() == ({other_path: a.DataManager.CHANGED}, b'', False)

			while not events.empty():
				assert events.get_nowait() == ({path: a.DataManager.CHANGED}, b'a', False)

			assert resource.read() == b'ab'
		finally:
			resource.unsubscribe()
			observer.unsubscribe()
			other.unsubscribe()

	# Retain the latest absolute byte range without growing the backing file.
	# ----------------------------------------------------------------------
	@classmethod
	def test_bounded_history(cls):
		resource = a.Stream(max_bytes=5)

		for data, start, end, expected in (
			(b'abc',       0,  3, b'abc'),
			(b'defg',      2,  7, b'cdefg'),
			(b'012345678', 11, 16, b'45678'),
			(b'9',         12, 17, b'56789')
		):
			resource.write(data)

			assert resource.start_position == start
			assert resource.end_position == end
			assert resource.read(start) == expected
			assert resource.read(start + 1, 2) == expected[1:3]
			assert os.fstat(resource._file.fileno()).st_size <= 5

		with TestCase().assertRaises(ValueError):
			resource.read(11, 1)

	# Closing announces EOF without discarding bytes or removing the identity.
	# ----------------------------------------------------------------------
	@classmethod
	def test_close(cls):
		a.start()
		resource = a.Stream()
		events   = Queue()
		path     = next(iter(resource.observed_ids))

		resource.subscribe(partial(cls._record, resource, events))

		try:
			assert events.get(timeout=2) == ({path: a.DataManager.ADDED}, b'', False)
			sleep(0.5)

			assert not resource.closed

			with patch.object(os, 'utime') as touch:
				resource.write(b'')
				touch.assert_not_called()

			assert resource.read() == b''
			assert resource.end_position == 0

			resource.write(b'output')
			cls._wait_for_state(events, path, (b'output', False))

			resource.close()
			cls._wait_for_state(events, path, (b'output', True))
			resource.close()

			assert resource.closed
			assert resource.read() == b'output'
			assert resource.end_position == 6
			assert os.path.isfile(path)
			assert resource.observed_ids == {path}

			with TestCase().assertRaises(ValueError):
				resource.write(b'late')
		finally:
			resource.unsubscribe()

	# Read binary data concurrently while the producer appends further bytes.
	# ----------------------------------------------------------------------
	@classmethod
	def test_concurrent_ranges(cls):
		resource = a.Stream()
		data     = bytes(range(256)) * 4096
		resource.write(data)

		with ThreadPoolExecutor(max_workers=3) as executor:
			first  = executor.submit(cls._read_repeatedly, resource, 1, data[1:1025])
			second = executor.submit(cls._read_repeatedly, resource, 4095, data[4095:8191])

			for _ in range(10):
				resource.write(data)

			first.result()
			second.result()

		assert resource.end_position == len(data) * 11
		assert resource.read(len(data) * 10) == data

	# Keep writes independent of live callbacks and expose the completed state.
	# ----------------------------------------------------------------------
	@classmethod
	def test_notification_visibility(cls):
		a.start()
		resource = a.Stream()
		events   = Queue()
		entered  = Event()
		release  = Event()
		path     = next(iter(resource.observed_ids))

		resource.subscribe(partial(cls._hold_notification, resource, events, entered, release))

		try:
			assert events.get(timeout=2) == ({path: a.DataManager.ADDED}, b'', False)
			sleep(0.5)

			with ThreadPoolExecutor(max_workers=1) as executor:
				try:
					first = executor.submit(resource.write, b'abc')
					assert entered.wait(5)
					first.result(timeout=2)
					cls._wait_for_state(events, path, (b'abc', False))

					with patch.object(os, 'utime', wraps=os.utime) as touch:
						for _ in range(200):
							second = executor.submit(resource.write, b'def')
							second.result(timeout=2)

						if sys.platform == 'darwin':
							a.Stream._metadata_queue.flush()
							assert 0 < touch.call_count < 200

					assert resource.read() == b'abc' + b'def' * 200
				finally:
					release.set()

			expected = b'abc' + b'def' * 200
			cls._wait_for_state(events, path, (expected, False))
			resource.close()
			cls._wait_for_state(events, path, (expected, True))
		finally:
			release.set()
			resource.unsubscribe()

	# Release the temporary identity when the unsubscribed stream is released.
	# ----------------------------------------------------------------------
	@classmethod
	def test_file_lifetime(cls):
		resource = a.Stream()
		path     = next(iter(resource.observed_ids))

		resource.write(b'abc')
		resource.close()
		assert os.path.isfile(path)

		del resource

		assert not os.path.exists(path)

		if sys.platform == 'darwin':
			a.Stream._metadata_queue.flush()
			assert not os.path.exists(path)


if __name__ == '__main__':
	TestStreamResource.run()
