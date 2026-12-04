# ==============================================================================
# TEST PROCESS
# ==============================================================================
# PURPOSE:
# Verify real child processes and application-owned history.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Integration assertions for the native contract.
# Delegates: Storage and notification delivery to Core.
# ==============================================================================

import os
import re
import signal
import subprocess
import sys
import tempfile

from queue import Queue
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch

from almasi import a


class TestProcess(a.Tester):

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Verify native stdin, independent pipe capture and final state.
	# ----------------------------------------------------------------------
	@classmethod
	def test_lifecycle(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('echo', [sys.executable, '-c', 'import sys; data = sys.stdin.buffer.read(); sys.stdout.buffer.write(data); sys.stderr.buffer.write(b"error"); sys.exit(7)'])
			with TestCase().assertRaises(RuntimeError):
				process.stdout

			try:
				process.start()
				stdout = process.stdout
				stderr = process.stderr
				state  = process.state
				assert state.load() == {'status': 'running', 'returncode': None}
				assert process.stdin.write(b'input') == 5
				process.stdin.close()
				assert process.wait(timeout=10) == 7
				assert process.stdout is stdout
				assert process.stderr is stderr
				assert process.state is state
				assert ''.join(text for _, text in stdout.read()) == 'input'
				assert ''.join(text for _, text in stderr.read()) == 'error'
				assert state.load() == {'status': 'exited', 'returncode': 7}
				assert os.path.dirname(stdout.get_path()) == os.path.dirname(state.get_path())
				assert os.path.relpath(state.get_path(), os.path.realpath(root)).split(os.sep)[:2] == ['processes', 'echo']
			finally:
				process.stop()

	# Drain both pipes beyond OS buffer capacity.
	# ----------------------------------------------------------------------
	@classmethod
	def test_large_output(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('large', [sys.executable, '-c', 'import os; os.write(1, b"a" * 1048576); os.write(2, b"b" * 1048576)'])
			try:
				process.start()
				assert process.wait(timeout=10) == 0
				assert ''.join(text for _, text in process.stdout.read()) == 'a' * 1048576
				assert ''.join(text for _, text in process.stderr.read()) == 'b' * 1048576
			finally:
				process.stop()

	# Observe real output and then terminate the child.
	# ----------------------------------------------------------------------
	@classmethod
	def test_stop(cls):
		a.start()
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('live', [sys.executable, '-u', '-c', 'import time; time.sleep(1); print("ready"); time.sleep(60)'])
			process.start()
			events       = Queue()
			subscription = process.stdout.subscribe(events.put)

			try:
				deadline = monotonic() + 10
				while ''.join(text for _, text in process.stdout.read()) != 'ready\n':
					events.get(timeout=max(0, deadline - monotonic()))

				assert ''.join(text for _, text in process.stdout.read()) == 'ready\n'
				with TestCase().assertRaises(subprocess.TimeoutExpired):
					process.wait(timeout=0)

				process.stop()
				assert process.wait(timeout=10) != 0
				assert process.state.load()['status'] == 'exited'
			finally:
				process.stop()
				subscription.unsubscribe()

	# Preserve the child's session isolation and graceful interrupt behavior.
	# ----------------------------------------------------------------------
	@classmethod
	def test_graceful_interrupt(cls):
		if os.name == 'posix':
			with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
				process = a.Process('interrupt', [sys.executable, '-u', '-c', 'import os,time; print(os.getsid(0)==os.getpid()); time.sleep(60)'])
				try:
					process.start()
					deadline = monotonic() + 10
					while ''.join(text for _, text in process.stdout.read()) != 'True\n' and monotonic() < deadline:
						sleep(0.05)
					assert ''.join(text for _, text in process.stdout.read()) == 'True\n'
					process.stop(signal.SIGINT)
					process.wait(timeout=10)
				finally:
					process.stop()

	# Reject a second launch and preserve history after releasing Process.
	# ----------------------------------------------------------------------
	@classmethod
	def test_single_launch(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('once', [sys.executable, '-c', 'print("once")'])
			process.start()
			assert process.wait(timeout=10) == 0
			path = process.stdout.get_path()

			with TestCase().assertRaises(RuntimeError):
				process.start()

			del process
			assert os.path.isfile(path)

	# Do not create a PID directory for a failed OS launch.
	# ----------------------------------------------------------------------
	@classmethod
	def test_launch_failure(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('invalid', [''])

			with TestCase().assertRaises(OSError):
				process.start()

			assert not os.path.exists(os.path.join(root, 'processes'))
			with TestCase().assertRaises(RuntimeError):
				process.state

	# Keep the completed state in the application's namespace.
	# ----------------------------------------------------------------------
	@classmethod
	def test_state_file_lifetime(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('state', [sys.executable, '-c', 'pass'])
			process.start()
			assert process.wait(timeout=10) == 0
			state = process.state
			path  = state.get_path()
			del process

			assert state.load() == {'status': 'exited', 'returncode': 0}
			assert os.path.isfile(path)

	# Prove that a secret spanning separate writes never reaches either log.
	# ----------------------------------------------------------------------
	@classmethod
	def test_redaction(cls):
		secret  = 'fixture.+[secret]é'
		pattern = re.compile(re.escape(secret))
		env     = dict(os.environ, TEST_PROCESS_SECRET=secret)
		command = [
			sys.executable, '-u', '-c',
			'import os,sys; s=os.environ["TEST_PROCESS_SECRET"]; '
			'sys.stdout.write("before "+s[:8]); '
			'print("partial", file=sys.stderr); sys.stdin.buffer.read(1); '
			'print(s[8:]+" "+s); print("error "+s, file=sys.stderr); '
			'sys.stdin.buffer.read(); sys.stdout.write("tail "+s)'
		]

		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('redaction', command, env=env, redact=pattern)
			process.start()

			try:
				deadline = monotonic() + 10

				while ''.join(text for _, text in process.stderr.read()) != 'partial\n' and monotonic() < deadline:
					sleep(0.01)

				assert ''.join(text for _, text in process.stderr.read()) == 'partial\n'
				assert process.stdout.read() == []
				assert process.stdin.write(b'1') == 1

				deadline = monotonic() + 10
				expected = 'before [REDACTED] [REDACTED]\n'

				while ''.join(text for _, text in process.stdout.read()) != expected and monotonic() < deadline:
					sleep(0.01)

				assert ''.join(text for _, text in process.stdout.read()) == expected
				process.stdin.close()
				assert process.wait(timeout=10) == 0
				assert ''.join(text for _, text in process.stdout.read()) == expected + 'tail [REDACTED]'
				assert ''.join(text for _, text in process.stderr.read()) == 'partial\nerror [REDACTED]\n'

				for stream in (process.stdout, process.stderr):
					with open(stream.get_path(), 'rb') as file:
						assert secret.encode() not in file.read()
			finally:
				process.stop()
				process.wait(timeout=10)

	# Preserve line and UTF-8 boundaries even across multiple native reads.
	# ----------------------------------------------------------------------
	@classmethod
	def test_redaction_long_line(cls):
		secret  = 'é' * 10000
		pattern = re.compile(re.escape(secret))
		command = [sys.executable, '-u', '-c', 'import sys; sys.stdout.buffer.write(("x"+chr(233)*10000+"\\r\\n").encode())']

		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('redaction-long', command, redact=pattern)
			process.start()

			try:
				assert process.wait(timeout=10) == 0
				assert ''.join(text for _, text in process.stdout.read()) == 'x[REDACTED]\r\n'
			finally:
				process.stop()

	# Reject non-text patterns before starting a child.
	# ----------------------------------------------------------------------
	@classmethod
	def test_redaction_type(cls):
		for pattern in ('secret', re.compile(b'secret')):
			with TestCase().assertRaises(TypeError):
				a.Process('invalid', [sys.executable], redact=pattern)
