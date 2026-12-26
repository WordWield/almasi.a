# ==============================================================================
# TEST CONTAINER
# ==============================================================================
# PURPOSE:
# Verify native container identity, lifecycle and external data preservation.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Disposable native integration fixtures and assertions.
# Delegates: Lifecycle to Container and fixture inspection to Docker Engine.
# ==============================================================================

import os
import tempfile
import time
from contextlib    import closing
from functools     import partial
from uuid          import uuid4
from unittest.mock import patch

import docker
from docker.errors import NotFound

import almasi
from almasi import a


class TestContainer(a.Tester):

	_IMAGE   = 'python:3.11-slim'                                     # Existing integration image.
	_FLAG    = 'ALMASI_TEST_DOCKER'                                   # Enable real Engine integration.
	_COMMAND = ['python', '-u', '-c', 'import time; time.sleep(600)']  # Keep fixtures alive.
	_APP_SOURCE = '''import asyncio
import subprocess
import sys
from almasi import a

application = a.extend('probe')
async def main():
	child = a.Process('petal', [sys.executable, '-c',
		'import sys; print("petal"); print("diagnostic", file=sys.stderr); sys.stdin.read()'])
	lifetime_future = await child.start()
	try:
		assert a.Process.processes == {'petal': child}
		subprocess.run([sys.executable, '-c',
			'from almasi import a; assert a.Process.processes == {}'], check=True)
		print('PASS registry identity and independent interpreter isolation', flush=True)
	finally:
		child.stdin.close()
		await lifetime_future.aget_result(timeout=10)
	assert child.state.load()['returncode'] == 0
	assert a.Process.processes == {}
	assert ''.join(text for _, text in child.stdout.read()) == 'petal\\n'
	assert ''.join(text for _, text in child.stderr.read()) == 'diagnostic\\n'

asyncio.run(main())
'''  # Native Process logging in a container.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Exercise the actual instance lifecycle against a disposable Engine fixture.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_lifecycle(cls, name, directory):
		container = a.Container(
			name, cls._IMAGE,
			command = ['python', '-u', '-c',
				'import time; time.sleep(2); open("/tmp/ready", "w").close(); time.sleep(600)'],
			labels  = {'owner': name},
			volumes = {directory: {'bind': '/external', 'mode': 'rw'}},
			healthcheck = {'test': ['CMD', 'test', '-f', '/tmp/ready'],
				'interval': 10**9, 'timeout': 10**9, 'start_period': 10**10, 'retries': 1}
		)
		assert await a.Container.get(name) is None

		try:
			await container.execute(['python', '-c', 'pass'])
		except RuntimeError:
			pass
		else:
			assert False, 'Unacquired container executed a command'

		try:
			await container.create()
			with closing(docker.from_env()) as client:
				assert not client.api.inspect_container(container.id)['State']['Running']

			caller_thread = a.Thread()
			caller_thread.start()
			try:
				lifetime_future = await caller_thread.run(container.start)
			finally:
				await caller_thread.astop()

			assert isinstance(lifetime_future, a.Future) and not lifetime_future.is_done()
			identifier = container.id
			assert identifier is not None

			with closing(docker.from_env()) as client:
				state = client.api.inspect_container(identifier)['State']
				assert state['Running'] and state['Health']['Status'] == 'healthy'
			assert await container.start() is lifetime_future

			found = await a.Container.get(name, labels={'owner': name})
			assert isinstance(found, a.Container)
			assert found.id == identifier and found.name == name

			acquired = a.Container(name, cls._IMAGE)
			acquired_future = await acquired.start()
			assert acquired.id == identifier

			result = await found.execute(
				['python', '-c', 'import os; print(os.getcwd(), os.environ["EXEC_PROBE"])'],
				workdir='/external', environment={'EXEC_PROBE': 'inside'}
			)
			assert result.exit_code == 0
			assert result.output == b'/external inside\n'

			result = await acquired.execute(
				['python', '-c', 'import sys; print("out"); print("err", file=sys.stderr); sys.exit(7)'],
				demux=True
			)
			assert result.exit_code == 7
			assert result.output == (b'out\n', b'err\n')

			for option in ('stream', 'socket'):
				try:
					await container.execute(['python', '-c', 'pass'], **{option: True})
				except ValueError:
					pass
				else:
					assert False, 'Unowned output transport was returned'

			with closing(docker.from_env()) as client:
				native = client.containers.get(identifier)

				for running in (True, False):
					if not running:
						native.stop()

					for operation in (
						a.Container.get(name, labels={'owner': 'foreign'}),
						a.Container(name, cls._IMAGE, labels={'owner': 'foreign'}).start()
					):
						try:
							await operation
						except ValueError:
							native.reload()
							assert native.attrs['State']['Running'] == running
						else:
							assert False, 'Foreign container was acquired or replaced'

				try:
					await found.start()
				except RuntimeError:
					native.reload()
					assert not native.attrs['State']['Running']
				else:
					assert False, 'Discovery of a live generation must not restart its retired execution'

				stopped = await a.Container.get(name, labels={'owner': name})
				assert stopped.id == identifier

			await lifetime_future.aget_result(timeout=10)
			await acquired_future.aget_result(timeout=10)
			with patch.object(docker, 'from_env', side_effect=AssertionError('Stopped handle contacted Engine')):
				assert await stopped.stop() is None
				assert await stopped.stop() is None
			assert (await a.Container.get(name)).id == identifier
			await stopped.destroy()
			await lifetime_future.aget_result(timeout=10)
			assert await a.Container.get(name) is None
			with closing(docker.from_env()) as client:
				try:
					client.containers.get(identifier)
				except NotFound:
					assert (await a.Container.get(name)) is None
				else:
					assert False, 'Physical container was not removed'

			with closing(docker.from_env()) as client:
				leftover = client.containers.create(cls._IMAGE, name=name, command=cls._COMMAND,
					labels={'owner': name})
				assert (await a.Container.get(name, labels={'owner': name})).id == leftover.id

			await (await a.Container.get(name, labels={'owner': name})).destroy()
			replacement = a.Container(name, cls._IMAGE, command=cls._COMMAND, labels={'owner': name})
			await replacement.create()
			replacement_future = await replacement.start()
			assert replacement.id != leftover.id

			try:
				assert replacement.id != identifier
				try:
					await container.execute(['python', '-c', 'pass'])
				except NotFound:
					pass
				else:
					assert False, 'Stale handle executed in replacement'
				await container.stop()
				assert (await a.Container.get(name)).id == replacement.id

				discovered = await a.Container.get(name)
				with patch.object(discovered, '__stop__', wraps=discovered.__stop__) as release:
					caller_thread = a.Thread.get_current()
					first_future  = caller_thread.run(discovered.stop)
					second_future = caller_thread.run(discovered.stop)
					assert await first_future is None
					assert await second_future is None
					assert release.call_count == 1
				with closing(docker.from_env()) as client:
					assert not client.api.inspect_container(replacement.id)['State']['Running']
				await replacement_future.aget_result(timeout=10)
				with patch.object(docker, 'from_env', side_effect=AssertionError('Repeated stop contacted Engine')):
					assert await discovered.stop() is None
			finally:
				await replacement_future.acancel()
				assert (await a.Container.get(name)).id == replacement.id
				await replacement.destroy()
				assert await a.Container.get(name) is None

			with open(os.path.join(directory, 'sentinel'), 'r') as file:
				assert file.read() == 'preserved'
		finally:
			with closing(docker.from_env()) as client:
				try:
					client.containers.get(name).remove(force=True, v=False)
				except NotFound:
					assert await a.Container.get(name) is None

	# Distinguish independent readiness observation from acquisition by an owner.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_registration_cancellation(cls, name):
		class Owner(a.Lifecycle):

			__children__ = 'children'  # Exclusive native child ownership.
			__thread__   = 'thread'    # Exercise remote mutation cancellation.

			children = None  # Published composition.
			thread   = None  # Dedicated owner destination.

			def __init__(self):
				self.children = {}

		container = a.Container(name, cls._IMAGE, command=cls._COMMAND,
			healthcheck={'test': ['CMD', 'false'], 'interval': 10**9,
				'timeout': 10**9, 'start_period': 60 * 10**9, 'retries': 1})
		owner         = Owner()
		caller_thread = a.Thread.get_current()

		try:
			await container.create()
			await owner.start()

			for operation in (container.start, partial(owner.register, 'child', container)):
				observation_future = caller_thread.run(operation)
				with closing(docker.from_env()) as client:
					native   = client.containers.get(container.id)
					deadline = time.monotonic() + 15
					while not native.attrs['State']['Running']:
						assert time.monotonic() < deadline
						await a.sleep(0.1)
						native.reload()

					assert native.attrs['State']['Health']['Status'] == 'starting'
					assert not observation_future.is_done()
					await observation_future.acancel()
					assert observation_future.status == a.Future.CANCELLED
					native.reload()

					if operation == container.start:
						assert native.attrs['State']['Running']
						await container.stop()
					else:
						assert not native.attrs['State']['Running']
						assert not owner.children
						await owner.stop()
						native.reload()
						assert not native.attrs['State']['Running']
		finally:
			try:
				await owner.stop()
			finally:
				await container.destroy()

	# Reject auto-removing instances on both acquisition paths without stopping them.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_auto_remove(cls, name):
		with closing(docker.from_env()) as client:
			native = client.containers.run(cls._IMAGE, name=name, command=cls._COMMAND,
				detach=True, auto_remove=True, volumes=['/anonymous'])

			try:
				for operation in (a.Container.get(name), a.Container(name, cls._IMAGE).start()):
					try:
						await operation
					except ValueError:
						native.reload()
						assert native.attrs['State']['Running']
					else:
						assert False, 'Auto-removing container was acquired'
			finally:
				native.stop()

	# Verify that an actual Almasi application retains native child Process logs.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_application(cls, name, directory):
		core   = os.path.dirname(a.__path__)
		loader = os.path.dirname(almasi.__file__)

		os.mkdir(os.path.join(directory, 'root'))

		with open(os.path.join(directory, 'probe.py'), 'w') as file:
			file.write(cls._APP_SOURCE)

		container = a.Container(
			name, cls._IMAGE,
			command=['sh', '-c', 'python -m pip install -q -r /libs/almasi.a/requirements.txt && '
				'cp -a /probe /tmp/application && exec python -u /tmp/application/probe.py'],
			environment={'PYTHONPATH': '/loader', 'ALMASI_PATH': '/libs', 'PYTHONDONTWRITEBYTECODE': '1'},
			volumes={
				core:      {'bind': '/libs/almasi.a', 'mode': 'ro'},
				loader:    {'bind': '/loader/almasi', 'mode': 'ro'},
				directory: {'bind': '/probe',        'mode': 'ro'}
			}
		)

		try:
			await container.create()
			await container.start()
			deadline = time.monotonic() + 150

			with closing(docker.from_env()) as client:
				native = client.containers.get(container.id)

				while native.attrs['State']['Running']:
					assert time.monotonic() < deadline
					await a.sleep(0.1)
					native.reload()

				output = native.logs().decode()
				assert native.attrs['State']['ExitCode'] == 0, output
				assert 'PASS registry identity and independent interpreter isolation' in output
				print('PASS registry identity and independent interpreter isolation', flush=True)
		finally:
			await container.destroy()

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Verify that the entity is resolved natively without contacting an Engine.
	# ----------------------------------------------------------------------
	@classmethod
	def test_identity(cls):
		container = a.Container('example', cls._IMAGE)

		assert type(container) is a.Container
		assert isinstance(container, a.PersistentLifecycle)
		assert not isinstance(container, a.Singleton)
		assert not hasattr(a.services, 'Docker')
		assert container.name == 'example'
		assert container.id is None
		assert not any(hasattr(a.Container, name) for name in (
			'delete', 'list', 'get_current', 'get_state', 'is_running', 'run'
		))

	# Run the native lifecycle only in the explicitly enabled Docker environment.
	# ----------------------------------------------------------------------
	@classmethod
	def test_engine(cls):
		if os.environ.get(cls._FLAG) == '1':
			with closing(docker.from_env()) as client:
				client.images.pull(cls._IMAGE)

			worker = a.Thread()
			worker.start()

			try:
				with tempfile.TemporaryDirectory() as directory:
					with open(os.path.join(directory, 'sentinel'), 'w') as file:
						file.write('preserved')

					name = 'almasi-container-' + uuid4().hex
					worker.run(cls._verify_lifecycle, name, directory).get_result(timeout=120)
					worker.run(cls._verify_auto_remove, name + '-auto').get_result(timeout=120)
					worker.run(cls._verify_registration_cancellation, name + '-cancel').get_result(timeout=120)

				with tempfile.TemporaryDirectory() as directory:
					worker.run(cls._verify_application, name + '-app', directory).get_result(timeout=200)
			finally:
				worker.stop()
		else:
			print('SKIP Container Engine integration; set ' + cls._FLAG + '=1', flush=True)
