# ==============================================================================
# CONTAINER
# ==============================================================================
# PURPOSE:
# Represent one independent Docker execution environment.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Launch configuration and the identity of the selected instance.
# Delegates: Lifetime to Lifecycle, physical state and commands to Docker Engine.
# ==============================================================================

import asyncio
import json
import os
import re
import socket

from collections.abc import AsyncGenerator
from contextlib      import asynccontextmanager, closing, suppress
from functools       import partial
from http            import HTTPStatus

import docker
from requests.exceptions      import Timeout as RequestTimeout
from docker.errors            import APIError, NotFound
from docker.models.containers import ExecResult

from almasi import a


class Container(a.PersistentLifecycle):

	_AUTO_REMOVE_ERROR = 'Automatic removal cannot guarantee volume preservation'  # Explain unsafe removal.
	_NAME_CONFLICT     = (  # Match Docker's native name-conflict message.
		'Conflict. The container name "{name}" is already in use by container "'
	)
	_ENDPOINT_CONFLICT = 'endpoint with name {name} already exists in network {network}'  # Native attach race.
	_READY_VARIABLE = 'ALMASI_READY_FIFO'  # Opt-in native application readiness path.
	_READY_TIMEOUT  = 180  # Bound an application startup without a live writer.
	_LOG_STREAMS       = ('stdout', 'stderr')  # Native log channels available to an observer.

	__thread__        = '_thread'  # Independent execution destination.
	__thread_daemon__ = True       # Preserve independent native execution.

	_name       = None  # Logical Docker container name.
	_image      = None  # Local native image ID selected by the caller.
	_options    = None  # Native creation options.
	_id         = None  # Immutable acquired native identity.
	_thread     = None  # Independent daemon destination.
	_generation = None  # Acquired native execution's start timestamp.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Describe an execution environment without contacting Docker.
	# ----------------------------------------------------------------------
	def __init__(
		self,
		name  : str,  # Logical Docker container name.
		image : str,  # Local native image ID.
		**options     # Native Docker container creation options.
	):
		self._name    = name
		self._image   = image
		self._options = options

	# Provision the described native resource independently of activation.
	# ----------------------------------------------------------------------
	async def __create__(self):
		if self._id is None and not self._options.get('auto_remove'):
			await a.run_in_thread(self._create)
		else:
			raise ValueError('Invalid container creation')

	# Activate or acquire an existing native instance and await application readiness.
	# ----------------------------------------------------------------------
	async def __start__(self):
		with closing(docker.from_env()) as client:
			native = self._get_native(client.containers, self._id or self._name, self._options.get('labels'))
			if native is not None and (self._generation is None or native.attrs['State']['Running']
					and native.attrs['State']['StartedAt'] == self._generation):
				self._id = native.id
				if not native.attrs['State']['Running']:
					native.start()
					native.reload()

				state = native.attrs['State']
				if state['Running']:
					self._generation = state['StartedAt']
				else:
					raise RuntimeError('Container is not running')
			else:
				raise RuntimeError('Container does not exist or its execution changed')

			environment = dict(value.split('=', 1) for value in native.attrs['Config']['Env'] or () if '=' in value)
			readiness   = environment.get(self._READY_VARIABLE)
			if readiness:
				async with asyncio.timeout(self._READY_TIMEOUT):
					await self._await_ready(client, native, readiness)
				state = self._get_state(client)

			if state is None:
				raise RuntimeError('Container changed or failed before readiness')

	# Observe the acquired execution without following a replacement.
	# ----------------------------------------------------------------------
	async def __serve__(self):
		with closing(docker.from_env()) as client:
			async with self._observe(self._open_events, client, {
				'container': [self._id], 'event': ['die', 'destroy']
			}, client.api.timeout) as read:
				while self._get_state(client) is not None:
					if await read() is None:
						raise RuntimeError('Docker lifetime observation ended')

	# Release the selected execution, including partial acquisition.
	# ----------------------------------------------------------------------
	def __stop__(self):
		self._release()
		self._generation = None

	# Remove the released native resource.
	# ----------------------------------------------------------------------
	async def __destroy__(self):
		await a.run_in_thread(self._release, True)

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Await the cancellable native FIFO reader on a local Engine connection.
	# ----------------------------------------------------------------------
	async def _await_ready(self, client, native, path):
		if native.exec_run(['mkfifo', '-m', '600', '--', path]).exit_code != 0:
			if native.exec_run(['test', '-p', path]).exit_code != 0:
				raise RuntimeError('Invalid container readiness FIFO')

		identifier = client.api.exec_create(self._id, [
			'timeout', str(self._READY_TIMEOUT), 'dd', f'if={path}', 'iflag=nofollow', 'count=0', 'status=none'
		], stdout=True, stderr=True)['Id']
		with (
			closing(client.api.exec_start(identifier, socket=True)) as raw,
			socket.socket(fileno=os.dup(raw.fileno())) as channel
		):
			channel.setblocking(False)
			try:
				if await asyncio.get_running_loop().sock_recv(channel, 1):
					raise RuntimeError('Container readiness reader failed')
			finally:
				with suppress(OSError):
					channel.shutdown(socket.SHUT_RDWR)
		state = client.api.exec_inspect(identifier)
		if state['Running'] or state['ExitCode'] != 0:
			raise RuntimeError('Container readiness reader failed')

	# Bound Engine subscription establishment but allow indefinitely idle event streams.
	# ----------------------------------------------------------------------
	@staticmethod
	def _open_events(client, filters, timeout):
		api = client.api
		response = api.get(f'{api.base_url}/events', params={'filters': json.dumps(filters)},
			stream=True, timeout=timeout)
		try:
			response.raise_for_status()
			response.raw.connection.sock.settimeout(None)
			result = docker.types.CancellableStream(response.iter_lines(chunk_size=1), response)
		except BaseException:
			response.close()
			raise

		return result

	# Share acquisition, cancellation and worker retirement across native streams.
	# ----------------------------------------------------------------------
	@staticmethod
	@asynccontextmanager
	async def _observe(operation, *args, **kwargs):
		worker_thread = a.Thread(daemon=True)
		worker_thread.start()
		stream_future = worker_thread.run(operation, *args, **kwargs)
		stream = None
		try:
			stream = await stream_future
			yield partial(worker_thread.run, next, stream, None)
		finally:
			try:
				if stream is None:
					with suppress(Exception):
						stream = await stream_future
				if stream is not None:
					stream.close()
			finally:
				await worker_thread.astop()

	# Resolve a native instance only if its ownership and volume guarantees hold.
	# ----------------------------------------------------------------------
	@classmethod
	def _get_native(cls, containers, identifier, labels=None):
		try:
			native = containers.get(identifier)
		except NotFound:
			native = None

		if native is None or not native.attrs['HostConfig']['AutoRemove']:
			if isinstance(labels, list):
				labels = dict.fromkeys(labels, '')

			if native is None or not labels or labels.items() <= (native.labels or {}).items():
				result = native
			else:
				raise ValueError('Container labels do not match')
		else:
			raise ValueError(cls._AUTO_REMOVE_ERROR)

		return result

	# Bind a handle to an existing instance without retaining a native connection.
	# ----------------------------------------------------------------------
	@classmethod
	def _find(cls, name, labels):
		with closing(docker.from_env()) as client:
			native = cls._get_native(client.containers, name, labels)
			result = None

			if native is not None:
				result             = cls(native.name, native.attrs['Image'])
				result._id         = native.id
				result._generation = native.attrs['State']['StartedAt'] if native.attrs['State']['Running'] else None

		return result

	# Create the native resource from a local image without acquiring another image.
	# ----------------------------------------------------------------------
	def _create(self):
		with closing(docker.from_env()) as client:
			try:
				native = client.containers.create(self._image, name=self._name, **self._options)
			except APIError as error:
				name = self._name if self._name.startswith('/') else '/' + self._name
				if error.status_code == HTTPStatus.CONFLICT and error.explanation is not None and (
					error.explanation.startswith(self._NAME_CONFLICT.format(name=name))
				):
					raise FileExistsError(f'Container {self._name!r} already exists') from error
				else:
					raise
			self._id = native.id


	# Observe only the originally acquired native execution.
	# ----------------------------------------------------------------------
	def _get_state(self, client):
		native = self._get_native(client.containers, self._id)
		state  = native.attrs['State'] if native is not None else None
		return state if state is not None and state['Running'] and state['StartedAt'] == self._generation else None

	# Release execution or existence by immutable native identity.
	# ----------------------------------------------------------------------
	def _release(self, is_destroying=False):
		if self._id is not None:
			with closing(docker.from_env()) as client, suppress(NotFound):
				native = self._get_native(client.containers, self._id)
				if native is not None:
					if is_destroying:
						native.remove(force=False, v=False)
					elif native.attrs['State']['Running'] and (
						self._generation is None or native.attrs['State']['StartedAt'] == self._generation):
						native.stop()

	# Run a command against the acquired native instance and retain its result.
	# ----------------------------------------------------------------------
	def _execute(self, cmd, **options):
		if self._id is not None:
			if not options.get('stream') and not options.get('socket'):
				with closing(docker.from_env()) as client:
					result = client.containers.get(self._id).exec_run(cmd, **options)
			else:
				raise ValueError('Execute requires buffered output')
		else:
			raise RuntimeError('Container has not been acquired')

		return result

	# Change native network membership without changing container execution.
	# ----------------------------------------------------------------------
	def _set_network(self, network: str, is_adding: bool) -> None:
		if self._id is not None:
			with closing(docker.from_env()) as client:
				native    = client.containers.get(self._id)
				target    = client.networks.get(network)
				networks  = native.attrs['NetworkSettings']['Networks'] or {}
				endpoint  = networks.get(target.name)
				is_member = endpoint is not None and (
					not endpoint.get('NetworkID') or endpoint['NetworkID'] == target.id
				)

				if is_adding and not is_member:
					try:
						target.connect(native.id)
					except APIError as error:
						conflict = self._ENDPOINT_CONFLICT.format(name=native.name, network=target.name)
						if error.status_code == HTTPStatus.FORBIDDEN and error.explanation == conflict:
							native.reload()
							endpoint = native.attrs['NetworkSettings']['Networks'].get(target.name)
							if not endpoint or endpoint['NetworkID'] != target.id:
								raise
						else:
							raise
				elif not is_adding and is_member:
					target.disconnect(native.id)
		else:
			raise RuntimeError('Container has not been acquired')

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Preserve the logical name independently of native instance identity.
	# ----------------------------------------------------------------------
	@property
	def name(self) -> str:
		return self._name

	# Identify the exact native instance once it has been acquired.
	# ----------------------------------------------------------------------
	@property
	def id(self) -> str | None:
		return self._id

	# Find an existing instance without provisioning or starting anything.
	# ----------------------------------------------------------------------
	@classmethod
	async def get(
		cls,
		name    : str,                                      # Native Docker container name or ID.
		*,
		labels  : dict[str, str] | list[str] | None = None, # Required native ownership labels.
		timeout : float | None = None                     # Optional wait for an exact native ID.
	) -> 'Container | None':
		if timeout is not None and not re.fullmatch(r'[a-f0-9]{64}', name):
			raise ValueError('Waiting requires a full native container ID')

		result   = None
		deadline = asyncio.timeout(timeout)
		try:
			async with deadline:
				result = await a.run_in_thread(cls._find, name, labels)
				if result is None and timeout is not None:
					with closing(await a.run_in_thread(docker.from_env)) as client:
						remaining = max(0.001, deadline.when() - asyncio.get_running_loop().time())
						async with cls._observe(cls._open_events, client, {
							'container': [name], 'event': ['create']
						}, min(remaining, client.api.timeout)) as read:
							result = await a.run_in_thread(cls._find, name, labels)
							while result is None and await read() is not None:
								result = await a.run_in_thread(cls._find, name, labels)
		except (TimeoutError, RequestTimeout):
			if not deadline.expired() and (deadline.when() is None
					or asyncio.get_running_loop().time() < deadline.when()):
				raise

		if timeout is not None and result is not None and result.id != name:
			raise ValueError('Container identity does not match')

		return result

	# Execute a command inside this container without blocking the calling thread.
	# ----------------------------------------------------------------------
	async def execute(
		self,
		cmd : str | list[str],  # Command and arguments inside this instance.
		**options               # Native buffered Docker exec options.
	) -> ExecResult:
		return await a.run_in_thread(self._execute, cmd, **options)

	# Follow native logs independently of the selected container's execution lifetime.
	# ----------------------------------------------------------------------
	async def tail(
		self,
		*streams: str  # Native stdout and/or stderr; omit to select both.
	) -> AsyncGenerator[bytes, None]:
		selected = set(streams or self._LOG_STREAMS)
		if self._id is not None:
			if selected <= set(self._LOG_STREAMS):
				with closing(await a.run_in_thread(docker.from_env)) as client:
					if self._is_starting and self._generation is None:
						async with self._observe(self._open_events, client, {
							'container': [self._id], 'event': ['start', 'die', 'destroy']
						}, client.api.timeout) as read:
							native = await a.run_in_thread(self._get_native, client.containers, self._id)
							if native is not None and not native.attrs['State']['Running'] and (
								self._is_starting and self._generation is None):
								event_future = read()
								await a.await_first(event_future, self._lifetime_future)
								if event_future.is_done():
									await event_future
					async with self._observe(
						client.api.logs, self._id,
						stdout = 'stdout' in selected,
						stderr = 'stderr' in selected,
						stream = True,
						follow = True
					) as read:
						while (chunk := await read()) is not None:
							yield chunk
			else:
				raise ValueError('Expected stdout and/or stderr')
		else:
			raise RuntimeError('Container has not been acquired')

	# Attach the acquired container to an existing network without restarting it.
	# ----------------------------------------------------------------------
	async def add_network(
		self,
		network: str  # Existing native Docker network name or ID.
	) -> None:
		await a.run_in_thread(self._set_network, network, True)

	# Detach the acquired container from a network without removing the network.
	# ----------------------------------------------------------------------
	async def remove_network(
		self,
		network: str  # Existing native Docker network name or ID.
	) -> None:
		await a.run_in_thread(self._set_network, network, False)

	# Also stop a discovered native instance without a local lifetime.
	# ----------------------------------------------------------------------
	async def stop(self) -> a.Future | None:
		async with self._admission_lock:
			lifetime_future = self._lifetime_future
			if lifetime_future is None and self._generation is not None:
				await a.run_in_thread(self.__stop__)

		if lifetime_future is not None:
			lifetime_future = await super().stop()

		return lifetime_future
