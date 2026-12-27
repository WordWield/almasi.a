# ==============================================================================
# TEST LOG RESOURCE
# ==============================================================================
# PURPOSE:
# Verify self-contained timestamped text records and observations.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Integration assertions for the native contract.
# Delegates: Storage and notification delivery to Core.
# ==============================================================================

import os
import sys
import tempfile

from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from time import sleep
from unittest import TestCase
from unittest.mock import patch

from almasi import a


class TestLogResource(a.Tester):

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Preserve inclusive time selection, record order and duplicate timestamps.
	# ----------------------------------------------------------------------
	@classmethod
	def test_timestamps(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'log_test')
			log       = directory.touch('data.log')
			module    = sys.modules[type(log).__module__]

			assert isinstance(log, a.File)
			assert log.read() == []

			with patch.object(module, 'time', side_effect=[10.0, 11.0, 11.0, 9.0]):
				for text in ('a', 'bc', 'd', 'e'):
					log.write(text)

			assert log.read(11.0) == [(11.0, 'bc'), (11.0, 'd')]
			assert log.read(12.0) == []
			assert directory.data.read() == [(10.0, 'a'), (11.0, 'bc'), (11.0, 'd'), (9.0, 'e')]
			assert directory.touch('data.log').read() == log.read()

	# Encode embedded separators reversibly in one physical line per write.
	# ----------------------------------------------------------------------
	@classmethod
	def test_text(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'log_test')
			log       = directory.touch('data.log')
			text      = 'Привет\nsecond\\n\r\t'
			log.write(text)
			log.write('')
			assert [entry[1] for entry in log.read()] == [text, '']

			with open(log.get_path(), 'rb') as file:
				assert len(file.readlines()) == 2

			assert os.listdir(root) == ['data.log']
			assert a.Directory(a, root, 'reopened').data.read() == log.read()

	# Ignore an interrupted final record without hiding invalid complete records.
	# ----------------------------------------------------------------------
	@classmethod
	def test_partial_utf8(cls):
		with tempfile.TemporaryDirectory() as root:
			log = a.Directory(a, root, 'log_test').touch('data.log')

			with open(log.get_path(), 'wb') as file:
				file.write(b'1.0\t"complete"\n2.0\t"\xe2\x82')

			assert log.read() == [(1.0, 'complete')]

			with open(log.get_path(), 'ab') as file:
				file.write(b'"\n')

			with TestCase().assertRaises(UnicodeDecodeError):
				log.read()

	# Reject invalid time bounds and nontext input.
	# ----------------------------------------------------------------------
	@classmethod
	def test_invalid_reads(cls):
		with tempfile.TemporaryDirectory() as root:
			log = a.Directory(a, root, 'log_test').touch('data.log')

			for position in (True, '1', float('nan'), float('inf')):
				with TestCase().assertRaises(ValueError):
					log.read(position)

			with TestCase().assertRaises(TypeError):
				log.write(b'not text')

	# Observe content changes using an ordinary Resource.
	# ----------------------------------------------------------------------
	@classmethod
	def test_notifications(cls):
		a.start()
		with tempfile.TemporaryDirectory() as root:
			log          = a.Directory(a, root, 'log_test').touch('data.log')
			events       = Queue()
			subscription = a.tests.TestResourceSubscriptions._observe(log, events.put)

			try:
				assert events.get(timeout=2) == {log.get_path(): a.DataManager.ADDED}
				sleep(0.5)
				log.write('abc')
				assert events.get(timeout=5) == {log.get_path(): a.DataManager.CHANGED}
				assert log.read()[0][1] == 'abc'
			finally:
				a.tests.TestResourceSubscriptions._release(subscription)

	# Track direct reads even when a file object was obtained outside the scope.
	# ----------------------------------------------------------------------
	@classmethod
	def test_tracking(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'tracking_test')
			stream    = directory.touch('data.stream')
			log       = directory.touch('records.log')
			stream.append(b'abc', binary=True)
			log.write('abc')
			original = a.File.read, a.Log.read

			with a.services.Tracker.track_reads() as resource:
				assert stream.read(binary=True, position=1) == b'bc'
				assert log.read()[0][1] == 'abc'

			assert resource.observed_ids == {stream.get_path(), log.get_path()}
			assert original == (a.File.read, a.Log.read)

	# Read complete records during concurrent append operations.
	# ----------------------------------------------------------------------
	@classmethod
	def test_concurrent_reads(cls):
		with tempfile.TemporaryDirectory() as root:
			log = a.Directory(a, root, 'log_test').touch('data.log')
			log.write('x')

			with ThreadPoolExecutor(max_workers=3) as pool:
				futures = [pool.submit(log.read) for _ in range(30)]
				for _ in range(100):
					log.write('x')

				for future in futures:
					assert all(text == 'x' for _, text in future.result())

			assert len(log.read()) == 101

	# Transform every record on this carrier without affecting another log.
	# ----------------------------------------------------------------------
	@classmethod
	def test_filter(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'log_test')
			log       = directory.touch('data.log')
			other     = directory.touch('other.log')

			log.filter = str.upper
			log.write('first\nsecond')
			log.write('third')
			other.write('plain')

			assert [text for _, text in log.read()] == ['FIRST\nSECOND', 'THIRD']
			assert [text for _, text in other.read()] == ['plain']

			log.filter = len
			try:
				log.write('invalid')
			except TypeError:
				assert len(log.read()) == 2
			else:
				assert False, 'A filter must return text'

			log.filter = None
			log.write('plain')
			assert log.read()[-1][1] == 'plain'
