# ==============================================================================
# TEST PROCESS
# ==============================================================================
# PURPOSE:
# Verify real child processes, pipe capture and observable completion.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Assertions about the public Process contract.
# Delegates: Process execution and resource ownership to Process.
# ==============================================================================

import os
import signal
import subprocess
import sys
from functools import partial
from queue     import Queue
from threading import Event
from time      import monotonic, sleep

from almasi import a


class TestProcess(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Capture lifecycle transitions through the ordinary resource contract.
	# ----------------------------------------------------------------------
	@classmethod
	def _record_state(cls, process, states, changed):
		states.put(process.state.read())

	# Wake the test as soon as real output becomes available.
	# ----------------------------------------------------------------------
	@classmethod
	def _signal(cls, output, event, changed):
		if a.DataManager.CHANGED in changed.values() and output.end_position:
			event.set()

	# Await a lifecycle snapshot without assuming one hint per transition.
	# ----------------------------------------------------------------------
	@classmethod
	def _wait_for_state(cls, states, expected):
		deadline = monotonic() + 5
		state    = None

		while state != expected:
			state = states.get(timeout=max(0, deadline - monotonic()))
			assert monotonic() <= deadline

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Verify stable resource identities, native stdin and final exit status.
	# ----------------------------------------------------------------------
	@classmethod
	def test_lifecycle(cls):
		process = a.Process([sys.executable, '-c', 'import sys; data = sys.stdin.buffer.read(); sys.stdout.buffer.write(data); sys.stderr.buffer.write(b"error"); sys.exit(7)'])
		stdout  = process.stdout
		stderr  = process.stderr
		state   = process.state
		states  = Queue()

		a.start()
		observation = a.Resource({state.get_path()})
		observation.subscribe(partial(cls._record_state, process, states))

		try:
			assert isinstance(state, a.File)
			assert state.read() == {'status': 'created', 'returncode': None}
			assert states.get(timeout=2) == state.read()
			assert not isinstance(process, a.Module)
			sleep(0.5)
			process.start()
			assert state.read() == {'status': 'running', 'returncode': None}
			cls._wait_for_state(states, state.read())

			assert process.stdin.write(b'input') == 5
			process.stdin.close()
			assert process.wait(timeout=10) == 7
			assert process.wait(timeout=10) == 7
			assert process.stdout is stdout
			assert process.stderr is stderr
			assert process.state is state
			assert isinstance(stdout, a.Log)
			assert isinstance(stderr, a.Log)
			assert ''.join(entry['text'] for entry in stdout.read(since=None)['log']) == 'input'
			assert ''.join(entry['text'] for entry in stderr.read(since=None)['log']) == 'error'
			assert stdout.read() == b'input'
			assert stderr.read() == b'error'
			assert stdout.closed and stderr.closed
			assert state.read() == {'status': 'exited', 'returncode': 7}
			cls._wait_for_state(states, state.read())
		finally:
			process.stop()
			observation.unsubscribe()

	# Drain more than the OS pipe capacity in both directions without waiting.
	# ----------------------------------------------------------------------
	@classmethod
	def test_large_output(cls):
		process = a.Process([sys.executable, '-c', 'import os; os.write(1, b"a" * 1048576); os.write(2, b"b" * 1048576)'])

		try:
			process.start()
			assert process.wait(timeout=10) == 0
			assert process.stdout.read() == b'a' * 1048576
			assert process.stderr.read() == b'b' * 1048576
		finally:
			process.stop()

	# Terminate a live child after seeing output, retaining its history.
	# ----------------------------------------------------------------------
	@classmethod
	def test_stop(cls):
		process = a.Process([sys.executable, '-u', '-c', 'import time; print("ready"); time.sleep(60)'])
		event   = Event()

		a.start()
		process.stdout.subscribe(partial(cls._signal, process.stdout, event))

		try:
			sleep(0.5)
			process.start()
			assert event.wait(10)
			assert process.stdout.read() == b'ready\n'

			try:
				process.wait(timeout=0)
			except subprocess.TimeoutExpired:
				timed_out = True
			else:
				timed_out = False

			assert timed_out
			process.stop()
			assert process.wait(timeout=10) != 0
			assert process.stdout.closed
			assert process.stderr.closed
			assert process.state.read()['status'] == 'exited'
		finally:
			process.stop()
			process.stdout.unsubscribe()

	# A supervised child handles one explicit interrupt and executes cleanup.
	# ----------------------------------------------------------------------
	@classmethod
	def test_graceful_interrupt(cls):
		if os.name == 'posix':
			process = a.Process([sys.executable, '-u', '-c', '''
import asyncio
import os

async def main():
	try:
		os.write(1, b'True\\n' if os.getsid(0) == os.getpid() else b'False\\n')
		await asyncio.Event().wait()
	finally:
		print('cleaned up')

try:
	asyncio.run(main())
except KeyboardInterrupt:
	print('stopped')
'''])
			event = Event()

			a.start()
			process.stdout.subscribe(partial(cls._signal, process.stdout, event))

			try:
				sleep(0.5)
				process.start()
				assert event.wait(10)
				assert process.stdout.read() == b'True\n'

				process.stop(signal.SIGINT)
				assert process.wait(timeout=10) == 0
				assert process.stdout.read() == b'True\ncleaned up\nstopped\n'
			finally:
				process.stop()
				process.stdout.unsubscribe()

	# Reuse the same retention policy independently for both child outputs.
	# ----------------------------------------------------------------------
	@classmethod
	def test_retention(cls):
		process = a.Process(
			[sys.executable, '-c', 'import sys; sys.stdout.write("abcdef"); sys.stderr.write("123456")'],
			max_bytes=3
		)

		try:
			process.start()
			assert process.wait(timeout=10) == 0
			assert process.stdout.start_position == 3
			assert process.stdout.read(3) == b'def'
			assert process.stderr.read(3) == b'456'
		finally:
			process.stop()

	# Reject a second launch without replacing the stable resource identities.
	# ----------------------------------------------------------------------
	@classmethod
	def test_single_launch(cls):
		process = a.Process([sys.executable, '-c', 'print("once")'])

		try:
			process.start()
			assert process.wait(timeout=10) == 0

			try:
				process.start()
			except RuntimeError:
				rejected = True
			else:
				rejected = False

			assert rejected
			assert process.stdout.read() == b'once\n'
		finally:
			process.stop()

	# Surface launch failure without creating a phantom running process.
	# ----------------------------------------------------------------------
	@classmethod
	def test_launch_failure(cls):
		process = a.Process([''])

		try:
			process.start()
		except OSError:
			rejected = True
		else:
			rejected = False

		assert rejected
		assert process.state.read()['status'] == 'created'

	# Retain the completed state file until the owning Process is released.
	# ----------------------------------------------------------------------
	@classmethod
	def test_state_file_lifetime(cls):
		process = a.Process([sys.executable, '-c', 'pass'])
		state   = process.state
		path    = state.get_path()

		assert os.path.isfile(path)
		process.start()
		assert process.wait(timeout=10) == 0
		assert state.read() == {'status': 'exited', 'returncode': 0}
		assert os.path.isfile(path)

		del process

		assert not os.path.exists(path)
