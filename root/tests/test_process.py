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

import asyncio
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile

from functools import partial
from queue import Queue
from time import monotonic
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
	async def _test_lifecycle(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('echo', [sys.executable, '-c', 'import sys; data = sys.stdin.buffer.read(); sys.stdout.buffer.write(data); sys.stderr.buffer.write(b"error"); sys.exit(7)'])
			assert process.stdout is None

			try:
				process_future = await process.start()
				stdout = process.stdout
				stderr = process.stderr
				state  = process.state
				assert state.load() == {'status': 'running', 'returncode': None}
				assert process.stdin.write(b'input') == 5
				process.stdin.close()
				await process_future.aget_result(timeout=10)
				assert process.state.load()['returncode'] == 7
				assert process.stdout is stdout
				assert process.stderr is stderr
				assert process.state is state
				assert ''.join(text for _, text in stdout.read()) == 'input'
				assert ''.join(text for _, text in stderr.read()) == 'error'
				assert state.load() == {'status': 'exited', 'returncode': 7}
				assert os.path.dirname(stdout.get_path()) == os.path.dirname(state.get_path())
				assert os.path.relpath(state.get_path(), os.path.realpath(root)).split(os.sep)[:2] == ['processes', 'echo']
			finally:
				await process.stop()

	# Drain both pipes beyond OS buffer capacity.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_large_output(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('large', [sys.executable, '-c', 'import os; os.write(1, b"a" * 1048576); os.write(2, b"b" * 1048576)'])
			try:
				process_future = await process.start()
				await process_future.aget_result(timeout=10)
				assert process.state.load()['returncode'] == 0
				assert ''.join(text for _, text in process.stdout.read()) == 'a' * 1048576
				assert ''.join(text for _, text in process.stderr.read()) == 'b' * 1048576
			finally:
				await process.stop()

	# Observe real output and then terminate the child.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_stop(cls):
		a.start()
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('live', [sys.executable, '-u', '-c', 'import time; time.sleep(1); print("ready"); time.sleep(60)'])
			process_future = await process.start()
			events       = Queue()
			subscription = process.stdout.subscribe(events.put)

			try:
				deadline = monotonic() + 10
				while ''.join(text for _, text in process.stdout.read()) != 'ready\n':
					await asyncio.to_thread(events.get, timeout=max(0, deadline - monotonic()))

				assert ''.join(text for _, text in process.stdout.read()) == 'ready\n'
				with TestCase().assertRaises(TimeoutError):
					await process_future.aget_result(timeout=0)

				assert await process.stop() is process_future
				assert process_future.status == a.Future.CANCELLED
				assert process.state.load()['returncode'] != 0
				assert process.state.load()['status'] == 'exited'
			finally:
				await process.stop()
				subscription.unsubscribe()

	# Preserve the child's session isolation and graceful interrupt behavior.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_graceful_interrupt(cls):
		if os.name == 'posix':
			with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
				process = a.Process('interrupt', [sys.executable, '-u', '-c', 'import os,time; print(os.getsid(0)==os.getpid()); time.sleep(60)'])
				try:
					process_future = await process.start()
					deadline = monotonic() + 10
					while ''.join(text for _, text in process.stdout.read()) != 'True\n' and monotonic() < deadline:
						await a.sleep(0.05)
					assert ''.join(text for _, text in process.stdout.read()) == 'True\n'
					process.send_signal(signal.SIGINT)
					await process_future.aget_result(timeout=10)
				finally:
					await process.stop()

	# Reject a second launch and preserve history after releasing Process.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_single_launch(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('once', [sys.executable, '-c', 'print("once")'])
			process_future = await process.start()
			await process_future.aget_result(timeout=10)
			assert process.state.load()['returncode'] == 0
			path = process.stdout.get_path()

			with TestCase().assertRaises(RuntimeError):
				process_future = await process.start()

			del process
			assert os.path.isfile(path)

	# Do not create a PID directory for a failed OS launch.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_launch_failure(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('invalid', [''])

			with TestCase().assertRaises(OSError):
				process_future = await process.start()

			assert not os.path.exists(os.path.join(root, 'processes'))
			assert process.state is None
			assert not any(name.startswith('invalid.') for name in os.listdir(a.Process._REGISTRY))

	# Keep the completed state in the application's namespace.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_state_file_lifetime(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('state', [sys.executable, '-c', 'pass'])
			process_future = await process.start()
			await process_future.aget_result(timeout=10)
			assert process.state.load()['returncode'] == 0
			state = process.state
			path  = state.get_path()
			del process

			assert state.load() == {'status': 'exited', 'returncode': 0}
			assert os.path.isfile(path)

	# Filter complete lines from both pipes even across separate child writes.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_filter_log(cls):
		secret = 'fixture.+[secret]é'
		mask   = partial(re.compile(re.escape(secret)).sub, '[REDACTED]')
		env    = dict(os.environ, TEST_PROCESS_SECRET=secret)

		command = [
			sys.executable, '-u', '-c',
			'import os,sys; s=os.environ["TEST_PROCESS_SECRET"]; '
			'sys.stdout.write("before "+s[:8]); '
			'print("partial", file=sys.stderr); sys.stdin.buffer.read(1); '
			'print(s[8:]+" "+s); print("error "+s, file=sys.stderr); '
			'sys.stdin.buffer.read(); sys.stdout.write("tail "+s)'
		]

		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('filtered', command, env=env, filter_log=mask)
			process_future = await process.start()

			try:
				assert process.stdout.filter is mask
				assert process.stderr.filter is mask

				deadline = monotonic() + 10
				while ''.join(text for _, text in process.stderr.read()) != 'partial\n' and monotonic() < deadline:
					await a.sleep(0.01)

				assert ''.join(text for _, text in process.stderr.read()) == 'partial\n'
				assert process.stdout.read() == []
				assert process.stdin.write(b'1') == 1

				deadline = monotonic() + 10
				expected = 'before [REDACTED] [REDACTED]\n'
				while ''.join(text for _, text in process.stdout.read()) != expected and monotonic() < deadline:
					await a.sleep(0.01)

				assert ''.join(text for _, text in process.stdout.read()) == expected
				process.stdin.close()
				await process_future.aget_result(timeout=10)
				assert process.state.load()['returncode'] == 0
				assert ''.join(text for _, text in process.stdout.read()) == expected + 'tail [REDACTED]'
				assert ''.join(text for _, text in process.stderr.read()) == 'partial\nerror [REDACTED]\n'

				for stream in (process.stdout, process.stderr):
					with open(stream.get_path(), 'rb') as file:
						assert secret.encode() not in file.read()
			finally:
				await process.stop()

	# Fail closed if a filter violates its return contract.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_filter_failure(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('invalid-filter', [sys.executable, '-c', 'print("private")'], filter_log=len)
			process_future = await process.start()

			try:
				await process_future.aget_result(timeout=10)
			except RuntimeError:
				assert process.stdout.read() == []
				assert process.state.load()['status'] == 'failed'
			else:
				assert False, 'Invalid filter result must fail capture'
			finally:
				await process.stop()

	# Isolate the real socket namespace for every native Process test.
	# ----------------------------------------------------------------------
	@classmethod
	def run(cls):
		with tempfile.TemporaryDirectory(dir='/tmp') as root:
			with patch.object(a.Process, '_REGISTRY', os.path.join(root, 'processes')):
				result = super().run()

		return result

	# Verify registration precedes readiness and retirement removes the address.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_live_instances(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			command = [sys.executable, '-c', 'import sys; sys.stdin.read()']
			first   = a.Process('registry-first', command)
			second  = a.Process('registry-second', command)

			first_future = await first.start()
			first_pid    = int(os.path.basename(os.path.dirname(first.state.get_path())))
			first_path   = os.path.join(a.Process._REGISTRY, f'registry-first.{first_pid}.sock')

			try:
				assert first_pid != os.getpid()
				assert os.path.exists(first_path)
				with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
					client.connect(first_path)

				second_future = await second.start()
				second_pid    = int(os.path.basename(os.path.dirname(second.state.get_path())))
				second_path   = os.path.join(a.Process._REGISTRY, f'registry-second.{second_pid}.sock')

				try:
					assert first_pid != second_pid
					assert os.path.exists(second_path)
					first.stdin.close()
					await first_future.aget_result(timeout=10)
					assert not os.path.exists(first_path)
					assert os.path.exists(second_path)
				finally:
					await second.stop()
			finally:
				await first.stop()

			assert not os.path.exists(second_path)

	# Reject a concurrent name without launching a second native child.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_instance_replacement(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			command = [sys.executable, '-c', 'import sys; sys.stdin.read()']
			first   = a.Process('registry\nshared', command)
			second  = a.Process('registry\nshared', command)

			first_future = await first.start()
			first_pid    = os.path.basename(os.path.dirname(first.state.get_path()))
			path         = os.path.join(a.Process._REGISTRY, f'registry\nshared.{first_pid}.sock')
			try:
				try:
					await second.start()
				except RuntimeError as error:
					assert 'already registered' in str(error)
				else:
					assert False, 'Duplicate name must be rejected'

				assert second.stdin is None
				assert os.path.exists(path)
			finally:
				await first.stop()

			assert not os.path.exists(path)
			second_future = await second.start()
			second_pid    = os.path.basename(os.path.dirname(second.state.get_path()))
			try:
				assert os.path.exists(os.path.join(a.Process._REGISTRY, f'registry\nshared.{second_pid}.sock'))
			finally:
				await second.stop()

	# Resolve the same execution by name or PID, even in another interpreter.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_lookup(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('lookup', [sys.executable, '-c', 'import sys; sys.stdin.read()'])
			lifetime_future = await process.start()

			try:
				pid = int(os.path.basename(os.path.dirname(process.state.get_path())))
				first  = a.Process['lookup']
				second = a.Process[pid]
				assert isinstance(first, a.Process)
				assert isinstance(second, a.Process)
				assert first.state.get_path() == second.state.get_path() == process.state.get_path()
				assert a.Process['missing'] is None

				script = '''import asyncio
import sys
from almasi import a
a.Process._REGISTRY = sys.argv[1]
process = a.Process[int(sys.argv[2])]
assert isinstance(process, a.Process)
assert process.state.load()['status'] == 'running'
future = asyncio.run(process.stop())
assert future.status == a.Future.CANCELLED
'''
				completed = await asyncio.to_thread(subprocess.run, [sys.executable, '-c', script,
					a.Process._REGISTRY, str(pid)], capture_output=True, text=True, timeout=15)
				assert completed.returncode == 0, completed.stderr
				assert lifetime_future.status == a.Future.CANCELLED
				assert a.Process['lookup'] is None

				replacement = a.Process('lookup', [sys.executable, '-c', 'import sys; sys.stdin.read()'])
				replacement_future = await replacement.start()

				try:
					old_future = await first.stop()
					assert old_future.status == a.Future.CANCELLED
					assert await first.stop() is old_future
					second.send_signal(signal.SIGKILL)
					assert not replacement_future.is_done()
				finally:
					await replacement.stop()
			finally:
				await process.stop()

	# Exercise cross-interpreter lookup and identity-safe termination.
	# ----------------------------------------------------------------------
	@classmethod
	def test_lookup(cls):
		asyncio.run(cls._test_lookup())

	# Detach an arbitrary executable from the interpreter that launched it.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_daemon(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			script = '''import asyncio
import os
import sys
from almasi import a

async def main():
	a.A.__app__ = a.Directory(a, sys.argv[2], 'process_test')
	a.Process._REGISTRY = sys.argv[1]
	process = a.Process('detached', ['/bin/sleep', '60'], daemon=True)
	await process.start()
	print(os.path.basename(os.path.dirname(process.state.get_path())), flush=True)

asyncio.run(main())
'''
			completed = await asyncio.to_thread(subprocess.run, [sys.executable, '-c', script,
				a.Process._REGISTRY, root], capture_output=True, text=True, timeout=40)
			assert completed.returncode == 0, completed.stderr
			pid     = int(completed.stdout.strip().splitlines()[-1])
			process = a.Process['detached']

			try:
				assert isinstance(process, a.Process)
				assert a.Process[pid] is not None
				assert process.state.load() == {'status': 'running', 'returncode': None}
			finally:
				if process is not None:
					lifetime_future = await process.stop()
					assert lifetime_future.status == a.Future.CANCELLED

			assert a.Process[pid] is None
			assert process.state.load()['status'] == 'exited'

	# Preserve the initiating handle's completion and explicit stop contracts.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_daemon_lifetime(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('detached-once', ['/bin/echo', 'hello'], daemon=True)
			lifetime_future = await process.start()
			await lifetime_future.aget_result(timeout=15)
			assert process.state.load()['returncode'] == 0
			assert ''.join(text for _, text in process.stdout.read()) == 'hello\n'

			process = a.Process('detached-stop', ['/bin/sleep', '60'], daemon=True)
			lifetime_future = await process.start()

			try:
				assert await process.stop() is lifetime_future
				assert lifetime_future.status == a.Future.CANCELLED
			finally:
				await process.stop()

	# Exercise detached ownership through the native runner.
	# ----------------------------------------------------------------------
	@classmethod
	def test_daemon(cls):
		asyncio.run(cls._test_daemon())

	@classmethod
	def test_daemon_lifetime(cls):
		asyncio.run(cls._test_daemon_lifetime())

	# A real independent interpreter leaves a socket after SIGKILL.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_crash_cleanup(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			script = '''import asyncio
import os
import sys
from almasi import a

async def main():
	a.A.__app__ = a.Directory(a, sys.argv[2], 'process_test')
	a.Process._REGISTRY = sys.argv[1]
	process = a.Process('crashed', [sys.executable, '-c', 'import sys; sys.stdin.read()'])
	await process.start()
	print(os.path.basename(os.path.dirname(process.state.get_path())), flush=True)
	await asyncio.Event().wait()

asyncio.run(main())
'''
			with subprocess.Popen([sys.executable, '-c', script, a.Process._REGISTRY, root],
				stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as owner:
				try:
					pid = int(await asyncio.wait_for(asyncio.to_thread(owner.stdout.readline), timeout=10))
					path = os.path.join(a.Process._REGISTRY, f'crashed.{pid}.sock')
					assert pid != owner.pid
					assert os.path.exists(path)
					process = a.Process('crashed', [sys.executable, '-c', 'import sys; sys.stdin.read()'])
					try:
						await process.start()
					except RuntimeError as error:
						assert 'already registered' in str(error)
					else:
						assert False, 'Independent owner must reserve the name'

					assert os.path.exists(path)
				finally:
					owner.kill()
					owner.wait(timeout=5)

				assert os.path.exists(path)
				deadline = monotonic() + 10

				while monotonic() < deadline:
					status = subprocess.run(['ps', '-p', str(pid), '-o', 'stat='],
						capture_output=True, text=True).stdout.strip()
					if not status or status.startswith('Z'):
						break

					await a.sleep(0.05)

				lifetime_future = await process.start()
				try:
					assert not os.path.exists(path)
				finally:
					await process.stop()

	# Exercise crash recovery through the existing native runner.
	# ----------------------------------------------------------------------
	@classmethod
	def test_crash_cleanup(cls):
		asyncio.run(cls._test_crash_cleanup())

	@classmethod
	def test_lifecycle(cls):
		asyncio.run(cls._test_lifecycle())

	@classmethod
	def test_large_output(cls):
		asyncio.run(cls._test_large_output())

	@classmethod
	def test_stop(cls):
		asyncio.run(cls._test_stop())

	@classmethod
	def test_graceful_interrupt(cls):
		asyncio.run(cls._test_graceful_interrupt())

	@classmethod
	def test_single_launch(cls):
		asyncio.run(cls._test_single_launch())

	@classmethod
	def test_launch_failure(cls):
		asyncio.run(cls._test_launch_failure())

	@classmethod
	def test_state_file_lifetime(cls):
		asyncio.run(cls._test_state_file_lifetime())

	@classmethod
	def test_filter_log(cls):
		asyncio.run(cls._test_filter_log())

	@classmethod
	def test_filter_failure(cls):
		asyncio.run(cls._test_filter_failure())

	@classmethod
	def test_live_instances(cls):
		asyncio.run(cls._test_live_instances())

	@classmethod
	def test_instance_replacement(cls):
		asyncio.run(cls._test_instance_replacement())

	# Fail the graceful signal while preserving actual forced termination.
	# ----------------------------------------------------------------------
	@staticmethod
	def _send_after_failure(send, sig):
		if sig == signal.SIGKILL:
			send(sig)
		else:
			raise OSError('Injected graceful signal failure')

	# Verify failed graceful delivery cannot bypass native escalation.
	# ----------------------------------------------------------------------
	@classmethod
	async def _test_signal_failure(cls):
		with tempfile.TemporaryDirectory() as root, patch.object(a.A, '__app__', a.Directory(a, root, 'process_test')):
			process = a.Process('signal-failure', [sys.executable, '-c', 'import time; time.sleep(60)'],
				stop_timeout=0.05)
			lifetime_future = await process.start()
			send = process.send_signal
			try:
				with patch.object(process, 'send_signal', side_effect=partial(cls._send_after_failure, send)) as signals:
					with TestCase().assertRaisesRegex(OSError, 'Injected graceful signal failure'):
						await asyncio.wait_for(process.stop(), timeout=5)

					assert [call.args for call in signals.call_args_list] == [(signal.SIGTERM,), (signal.SIGKILL,)]
				assert lifetime_future.status == a.Future.FAILED
				assert process.state.load()['returncode'] == -signal.SIGKILL
				assert process.stdin.closed
				assert not any(name.startswith('signal-failure.') for name in os.listdir(a.Process._REGISTRY))
			finally:
				send(signal.SIGKILL)
				await a.await_all(lifetime_future)

	# Exercise the failed graceful signal on an actual child.
	# ----------------------------------------------------------------------
	@classmethod
	def test_signal_failure(cls):
		asyncio.run(cls._test_signal_failure())
