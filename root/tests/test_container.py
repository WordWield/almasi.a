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

import asyncio
import os
import socket
import tempfile
import time
from contextlib    import aclosing, closing
from functools     import partial
from http          import HTTPStatus
from uuid          import uuid4
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import docker as docker_sdk
from docker.errors import APIError, NotFound
from requests.exceptions import Timeout as RequestTimeout

from almasi import a


class TestContainer(a.Tester):

	_IMAGE   = 'python:3.11-slim'                                     # Existing integration image.
	_FLAG    = 'ALMASI_TEST_DOCKER'                                   # Enable real Engine integration.
	_COMMAND = ['sleep', '600']  # Keep fixtures alive.
	_FIXTURE = os.path.join(os.path.dirname(__file__), 'container_fixture.py')  # Native test process.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Verify that only Docker's exact native container-name conflict is normalized.
	# ----------------------------------------------------------------------
	@classmethod
	def _verify_name_conflict(cls):
		name      = 'almasi-name-conflict'
		container = a.Container(name, cls._IMAGE)
		client    = Mock()
		conflict = docker_sdk.errors.APIError(
			'Conflict',
			response=Mock(status_code=409),
			explanation=(
				f'Conflict. The container name "/{name}" is already in use by container "existing". '
				'You have to remove (or rename) that container to be able to reuse that name.'
			)
		)
		client.containers.create.side_effect = conflict

		with patch.object(docker_sdk, 'from_env', return_value=client):
			try:
				container._create()
			except FileExistsError as error:
				assert error.__cause__ is conflict
			else:
				assert False, 'Native container name conflict was not normalized'

		for status, explanation in (
			(HTTPStatus.CONFLICT, 'Conflict. The container name "/another" is already in use by container "existing".'),
			(HTTPStatus.CONFLICT, 'Conflict. The network already exists.'),
			(HTTPStatus.INTERNAL_SERVER_ERROR, conflict.explanation)
		):
			error = docker_sdk.errors.APIError(
				'API failure', response=Mock(status_code=status), explanation=explanation
			)
			client.containers.create.side_effect = error
			with patch.object(docker_sdk, 'from_env', return_value=client):
				try:
					container._create()
				except docker_sdk.errors.APIError as actual:
					assert actual is error
				else:
					assert False, 'Unrelated Engine error was normalized'

	# Exercise the actual instance lifecycle against a disposable Engine fixture.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_lifecycle(cls, name, directory):
		container = a.Container(
			name, cls._IMAGE,
			command = cls._COMMAND,
			labels  = {'owner': name},
			volumes = {directory: {'bind': '/external', 'mode': 'rw'},
				cls._FIXTURE: {'bind': '/fixture.py', 'mode': 'ro'}}
		)
		assert await a.Container.get(name) is None

		try:
			await container.execute(['true'])
		except RuntimeError:
			pass
		else:
			assert False, 'Unacquired container executed a command'

		try:
			await container.create()
			identifier = container.id
			assert identifier is not None
			with closing(docker_sdk.from_env()) as client:
				assert not client.api.inspect_container(identifier)['State']['Running']

			duplicate = a.Container(name, cls._IMAGE)
			try:
				await duplicate.create()
			except FileExistsError as error:
				assert isinstance(error.__cause__, docker_sdk.errors.APIError)
				assert error.__cause__.status_code == HTTPStatus.CONFLICT
			else:
				assert False, 'Native duplicate container name was not rejected'
			container = await a.Container.get(name, labels={'owner': name})
			assert container is not None and container.id == identifier

			caller_thread = a.Thread()
			caller_thread.start()
			try:
				lifetime_future = await caller_thread.run(container.start)
			finally:
				await caller_thread.astop()

			assert isinstance(lifetime_future, a.Future) and not lifetime_future.is_done()
			with closing(docker_sdk.from_env()) as client:
				state = client.api.inspect_container(identifier)['State']
				assert state['Running']
			assert await container.start() is lifetime_future

			found = await a.Container.get(name, labels={'owner': name})
			assert isinstance(found, a.Container)
			assert found.id == identifier and found.name == name

			acquired = a.Container(name, cls._IMAGE)
			acquired_future = await acquired.start()
			assert acquired.id == identifier

			result = await found.execute(
				['python', '/fixture.py', 'environment'],
				workdir='/external', environment={'EXEC_PROBE': 'inside'}
			)
			assert result.exit_code == 0
			assert result.output == b'/external inside\n'

			result = await acquired.execute(
				['python', '/fixture.py', 'fail'],
				demux=True
			)
			assert result.exit_code == 7
			assert result.output == (b'out\n', b'err\n')

			for option in ('stream', 'socket'):
				try:
					await container.execute(['true'], **{option: True})
				except ValueError:
					pass
				else:
					assert False, 'Unowned output transport was returned'

			with closing(docker_sdk.from_env()) as client:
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
			with patch.object(docker_sdk, 'from_env', side_effect=AssertionError('Stopped handle contacted Engine')):
				assert await stopped.stop() is None
				assert await stopped.stop() is None
			assert (await a.Container.get(name)).id == identifier
			await stopped.destroy()
			await lifetime_future.aget_result(timeout=10)
			assert await a.Container.get(name) is None
			with closing(docker_sdk.from_env()) as client:
				try:
					client.containers.get(identifier)
				except NotFound:
					assert (await a.Container.get(name)) is None
				else:
					assert False, 'Physical container was not removed'

			with closing(docker_sdk.from_env()) as client:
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
					await container.execute(['true'])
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
				with closing(docker_sdk.from_env()) as client:
					assert not client.api.inspect_container(replacement.id)['State']['Running']
				await replacement_future.aget_result(timeout=10)
				with patch.object(docker_sdk, 'from_env', side_effect=AssertionError('Repeated stop contacted Engine')):
					assert await discovered.stop() is None
			finally:
				await replacement_future.acancel()
				assert (await a.Container.get(name)).id == replacement.id
				await replacement.destroy()
				assert await a.Container.get(name) is None

			with open(os.path.join(directory, 'sentinel'), 'r') as file:
				assert file.read() == 'preserved'
		finally:
			with closing(docker_sdk.from_env()) as client:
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
			environment={'ALMASI_READY_FIFO': '/run/almasi-ready'})
		owner         = Owner()
		caller_thread = a.Thread.get_current()

		try:
			await container.create()
			await owner.start()

			for operation in (container.start, partial(owner.register, 'child', container)):
				observation_future = caller_thread.run(operation)
				with closing(docker_sdk.from_env()) as client:
					native   = client.containers.get(container.id)
					deadline = time.monotonic() + 15
					while not native.attrs['State']['Running']:
						assert time.monotonic() < deadline
						await a.sleep(0.1)
						native.reload()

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
		with closing(docker_sdk.from_env()) as client:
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

	# Verify independent native log observers, idle cancellation and retained output.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_tail(cls, name):
		container = a.Container(name, cls._IMAGE, command=['python', '-u', '/fixture.py', 'tail'],
			volumes={cls._FIXTURE: {'bind': '/fixture.py', 'mode': 'ro'}})
		try:
			await container.create()
			await container.start()

			for selector in ('stdout', 'stderr'):
				async with aclosing(container.tail(selector)) as output:
					async with asyncio.timeout(10):
						assert await anext(output) == (b'out\n' if selector == 'stdout' else b'err\n')

			async with aclosing(container.tail('stdout')) as one, aclosing(container.tail('stderr')) as two:
				async with asyncio.timeout(10):
					assert await anext(one) == b'out\n'
					assert await anext(two) == b'err\n'

				caller_thread = a.Thread.get_current()
				first_future  = caller_thread.run(anext, one)
				second_future = caller_thread.run(anext, two)
				await a.sleep(0.2)
				assert not first_future.is_done() and not second_future.is_done()

				async with asyncio.timeout(5):
					await a.cancel_all(first_future, second_future)
				assert first_future.status == second_future.status == a.Future.CANCELLED
				assert (await container.execute(['true'])).exit_code == 0

			await container.stop()
			async with aclosing(container.tail()) as output:
				async with asyncio.timeout(10):
					retained = b''.join([chunk async for chunk in output])
				assert b'out\n' in retained and b'err\n' in retained

			async with aclosing(container.tail('invalid')) as output:
				try:
					await anext(output)
				except ValueError:
					...
				else:
					assert False, 'Invalid native stream accepted'
		finally:
			await container.destroy()

		print('PASS independent native log observers and idle cancellation', flush=True)

	# Verify live network attachment, idempotence, and immutable container identity.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_networks(cls, name):
		with closing(docker_sdk.from_env()) as client:
			first = client.networks.create(name + '-first', driver='bridge')
			try:
				second = client.networks.create(name + '-second', driver='bridge')
				try:
					container = a.Container(name, cls._IMAGE, command=cls._COMMAND, network=first.id)
					try:
						await container.create()
						await container.start()
						native     = client.containers.get(container.id)
						generation = native.attrs['State']['StartedAt']

						conflict = APIError('Duplicate endpoint', response=Mock(status_code=HTTPStatus.FORBIDDEN),
							explanation=f'endpoint with name {native.name} already exists in network {second.name}')
						with patch.object(type(second), 'connect', side_effect=conflict):
							try:
								await container.add_network(second.id)
							except APIError as error:
								assert error is conflict
							else:
								assert False, 'Conflict without native membership was accepted'

						peer = await a.Container.get(name)
						caller_thread = a.Thread.get_current()
						first_future  = caller_thread.run(container.add_network, second.id)
						second_future = caller_thread.run(peer.add_network, second.name)
						try:
							await first_future
							await second_future
						finally:
							await a.cancel_all(first_future, second_future)

						await container.add_network(second.name)
						native.reload()
						assert set(native.attrs['NetworkSettings']['Networks']) == {first.name, second.name}

						await container.remove_network(second.name)
						await container.remove_network(second.id)
						native.reload()
						assert set(native.attrs['NetworkSettings']['Networks']) == {first.name}
						assert native.attrs['State']['Running']
						assert native.attrs['State']['StartedAt'] == generation
						assert (await container.execute(['true'])).exit_code == 0
					finally:
						await container.destroy()

					replacement = a.Container(name, cls._IMAGE, command=cls._COMMAND, network=first.id)
					try:
						await replacement.create()
						await replacement.start()
						for operation in (container.add_network, container.remove_network):
							try:
								await operation(first.id)
							except NotFound:
								...
							else:
								assert False, 'Stale container handle changed network membership'

						native = client.containers.get(replacement.id)
						assert set(native.attrs['NetworkSettings']['Networks']) == {first.name}
					finally:
						await replacement.destroy()
				finally:
					second.remove()
			finally:
				first.remove()

		print('PASS dynamic native network membership and stale-handle isolation', flush=True)

	# Verify native FIFO startup and reattachment without HTTP or log readiness.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_fifo(cls, name):
		container = a.Container(name, cls._IMAGE, command=['python', '/fixture.py', 'ready'],
			volumes={cls._FIXTURE: {'bind': '/fixture.py', 'mode': 'ro'}},
			environment={'ALMASI_READY_FIFO': '/run/almasi-ready'}, init=True,
			healthcheck={'test': ['CMD', 'false'], 'interval': 10**9, 'timeout': 10**9, 'retries': 1})
		try:
			await container.create()
			start = time.monotonic()
			lifetime_future = await container.start()
			assert time.monotonic() - start >= 0.5
			with closing(docker_sdk.from_env()) as client:
				assert client.api.inspect_container(container.id)['State']['Running']
			acquired = await a.Container.get(name)
			acquired_future = await acquired.start()
			assert not lifetime_future.is_done() and not acquired_future.is_done()
			await container.stop()
			await acquired_future.aget_result(timeout=10)
		finally:
			await container.destroy()

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Verify identity and native name-conflict mapping without contacting an Engine.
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

		cls._verify_name_conflict()

		identifier = 'a' * 64
		found      = Mock(id=identifier)
		labels     = {'owner': 'example'}
		worker     = a.Thread()
		worker.start()
		try:
			client = Mock()
			client.api.timeout = 60
			with (
				patch.object(docker_sdk, 'from_env', return_value=client),
				patch.object(a.Container, '_open_events', return_value=(event for event in ({'Action': 'create'},)))
			):
				with patch.object(a.Container, '_find', side_effect=[None, None, found]) as find:
					assert worker.run(a.Container.get, identifier, labels=labels, timeout=2).get_result() is found
					assert find.call_count == 3
					assert all(call.args == (identifier, labels) for call in find.call_args_list)
				with patch.object(a.Container, '_find', return_value=None) as find:
					assert worker.run(a.Container.get, identifier).get_result() is None
					find.assert_called_once()
					observation = MagicMock()
					observation.__aenter__.return_value = AsyncMock(side_effect=partial(asyncio.sleep, 1))
					with patch.object(a.Container, '_observe', return_value=observation):
						assert worker.run(a.Container.get, identifier, timeout=0.02).get_result() is None
		finally:
			worker.stop()

		client = Mock()
		client.containers.create.side_effect = docker_sdk.errors.ImageNotFound('missing image')
		with patch.object(docker_sdk, 'from_env', return_value=client):
			try:
				container._create()
			except docker_sdk.errors.ImageNotFound:
				assert not client.images.mock_calls
			else:
				assert False, 'A missing image must not trigger implicit acquisition'

	# End an idle startup log observation when the admitted lifetime terminates.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_failed_start_tail(cls):
		container = a.Container('failed-start-tail', cls._IMAGE)
		container._id = 'fixture'
		container._ready_future = a.Future()
		container._lifetime_future = a.Future()
		client = Mock()
		native = Mock(attrs={'State': {'Running': False}})
		event_future = a.Future()
		end_future = a.Future()
		end_future.set_result(None)
		events = MagicMock()
		logs = MagicMock()
		read_event = Mock(return_value=event_future)
		events.__aenter__.return_value = read_event
		logs.__aenter__.return_value = Mock(return_value=end_future)

		with (
			patch.object(docker_sdk, 'from_env', return_value=client),
			patch.object(container, '_get_native', return_value=native),
			patch.object(container, '_observe', side_effect=[events, logs]),
		):
			async with aclosing(container.tail()) as output:
				output_future = a.Thread.get_current().run(anext, output, None)
				try:
					async with asyncio.timeout(5):
						while not read_event.called:
							await a.sleep(0.01)
						assert not output_future.is_done()
						container._lifetime_future.set_result(None)
						assert await output_future is None
					assert not event_future.is_done()
				finally:
					await output_future.acancel()

	# Exercise the failed native start observation without a Docker dependency.
	# ----------------------------------------------------------------------
	@classmethod
	def test_failed_start_tail(cls):
		worker_thread = a.Thread()
		worker_thread.start()
		try:
			worker_thread.run(cls._verify_failed_start_tail).get_result(timeout=10)
		finally:
			worker_thread.stop()

	# Verify a stalled subscription is bounded without imposing an idle stream timeout.
	# ----------------------------------------------------------------------
	@classmethod
	def test_event_subscription(cls):
		with socket.create_server(('127.0.0.1', 0)) as listener:
			with closing(docker_sdk.DockerClient(
				base_url=f'tcp://127.0.0.1:{listener.getsockname()[1]}', version='1.44'
			)) as client:
				started = time.monotonic()
				try:
					a.Container._open_events(client, {'event': ['die']}, 0.1)
				except RequestTimeout:
					assert time.monotonic() - started < 2
				else:
					assert False, 'Stalled Engine subscription did not time out'

	# Run the native lifecycle only in the explicitly enabled Docker environment.
	# ----------------------------------------------------------------------
	@classmethod
	def test_engine(cls):
		if os.environ.get(cls._FLAG) == '1':
			with closing(docker_sdk.from_env()) as client:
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
					worker.run(cls._verify_tail, name + '-tail').get_result(timeout=60)
					worker.run(cls._verify_fifo, name + '-fifo').get_result(timeout=30)
				worker.run(cls._verify_networks, name + '-networks').get_result(timeout=60)

			finally:
				worker.stop()
		else:
			print('SKIP Container Engine integration; set ' + cls._FLAG + '=1', flush=True)

