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

from contextlib import closing, suppress

import docker
from docker.errors            import NotFound
from docker.models.containers import ExecResult

from almasi import a


class Container(a.PersistentLifecycle):

	_AUTO_REMOVE_ERROR = 'Automatic removal cannot guarantee volume preservation'  # Explain unsafe removal.
	_POLL_INTERVAL     = 1  # Observe native health and termination in seconds.

	__thread__                = '_thread'  # Independent execution destination.
	__thread_daemon__         = True       # Preserve independent native execution.
	__cancel_start_on_error__ = False      # Observer cancellation does not stop Docker.

	_name       = None  # Logical Docker container name.
	_image      = None  # Existing image reference.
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
		image : str,  # Existing Docker image reference.
		**options     # Native Docker container creation options.
	):
		self._name    = name
		self._image   = image
		self._options = options
		self._id      = None

	# Provision the described native resource independently of activation.
	# ----------------------------------------------------------------------
	async def __create__(self):
		await a.run_in_thread(self._create)

	# Activate or acquire an existing native instance and await native health.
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

		while state is not None and state.get('Health', {}).get('Status') == 'starting':
			await a.sleep(self._POLL_INTERVAL)
			state = self._get_state()

		if state is None or state.get('Health', {}).get('Status', 'healthy') != 'healthy':
			raise RuntimeError('Container changed or failed before readiness')

	# Observe the acquired execution without following a replacement.
	# ----------------------------------------------------------------------
	async def __serve__(self):
		while self._get_state() is not None:
			await a.sleep(self._POLL_INTERVAL)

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

	# Provision without starting or replacing a native resource.
	# ----------------------------------------------------------------------
	def _create(self):
		if self._id is None and not self._options.get('auto_remove'):
			with closing(docker.from_env()) as client:
				self._id = client.containers.create(self._image, name=self._name, **self._options).id
		else:
			raise ValueError('Invalid container creation')

	# Observe only the originally acquired native execution.
	# ----------------------------------------------------------------------
	def _get_state(self):
		with closing(docker.from_env()) as client:
			native = self._get_native(client.containers, self._id)
			state  = native.attrs['State'] if native is not None else None
			result = state if state is not None and state['Running'] and state['StartedAt'] == self._generation else None

		return result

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
		name   : str,                                      # Logical Docker container name.
		*,
		labels : dict[str, str] | list[str] | None = None  # Required native ownership labels.
	) -> 'Container | None':
		return await a.run_in_thread(cls._find, name, labels)

	# Execute a command inside this container without blocking the calling thread.
	# ----------------------------------------------------------------------
	async def execute(
		self,
		cmd : str | list[str],  # Command and arguments inside this instance.
		**options               # Native buffered Docker exec options.
	) -> ExecResult:
		return await a.run_in_thread(self._execute, cmd, **options)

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
