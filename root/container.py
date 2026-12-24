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


class Container(a.Lifecycle):

	_AUTO_REMOVE_ERROR = 'Automatic removal cannot guarantee volume preservation'  # Explain unsafe removal.
	_POLL_INTERVAL     = 1  # Observe native readiness and termination in seconds.

	__thread__ = '_thread'  # Independent execution destination for the container lifetime.

	_name       = None  # Logical Docker container name.
	_image      = None  # Existing image reference.
	_options    = None  # Native creation options.
	_id         = None  # Immutable acquired native identity.
	_thread     = None  # Independent daemon destination.
	_generation = None  # Ready native execution's start timestamp.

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

	# Wait for the selected execution's native health before publishing readiness.
	# ----------------------------------------------------------------------
	async def __start__(self):
		state      = await a.run_in_thread(self._start)
		generation = state['StartedAt']
		has_health = 'Health' in state

		while self._is_generation(state, generation) and state.get('Health', {}).get('Status') == 'starting':
			await a.sleep(self._POLL_INTERVAL)
			state = await a.run_in_thread(self._get_state)

		is_ready = not has_health or (
			self._is_generation(state, generation) and state.get('Health', {}).get('Status') == 'healthy'
		)
		if is_ready:
			self._generation = generation
		else:
			raise RuntimeError('Container changed or failed before readiness')

	# Observe the actual native execution rather than the acquiring Platform.
	# ----------------------------------------------------------------------
	async def __serve__(self):
		while self._is_generation(await a.run_in_thread(self._get_state), self._generation):
			await a.sleep(self._POLL_INTERVAL)

		self._generation = None

	# Release an admitted execution on explicit lifetime cancellation or failure.
	# ----------------------------------------------------------------------
	async def __stop__(self):
		if self._generation is not None:
			await a.run_in_thread(self._stop)
			self._generation = None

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
				result     = cls(native.name, native.attrs['Image'])
				result._id = native.id

		return result

	# Acquire a running environment or validate the exact previously discovered instance.
	# ----------------------------------------------------------------------
	def _start(self):
		if not self._options.get('auto_remove'):
			with closing(docker.from_env()) as client:
				if self._id is None:
					native = self._get_native(client.containers, self._name, self._options.get('labels'))

					if native is not None and not native.attrs['State']['Running']:
						native.remove(force=False, v=False)
						native = None

					if native is None:
						native = client.containers.create(self._image, name=self._name, **self._options)

					self._id = native.id

					if not native.attrs['State']['Running']:
						native.start()
						native.reload()
					result = native.attrs['State']
				else:
					native = self._get_native(client.containers, self._id)

					if native is not None and native.attrs['State']['Running']:
						result = native.attrs['State']
					else:
						raise RuntimeError('Container is not running')
		else:
			raise ValueError(self._AUTO_REMOVE_ERROR)

		return result

	# Read the exact acquired native identity without following a replacement.
	# ----------------------------------------------------------------------
	def _get_state(self):
		with closing(docker.from_env()) as client:
			native = self._get_native(client.containers, self._id)
			result = native.attrs['State'] if native is not None else None

		return result

	# Confirm that the original native execution is still running.
	# ----------------------------------------------------------------------
	@staticmethod
	def _is_generation(state, generation):
		return state is not None and state['Running'] and state['StartedAt'] == generation

	# Remove only the acquired instance after requesting graceful shutdown.
	# ----------------------------------------------------------------------
	def _stop(self):
		if self._id is not None:
			with closing(docker.from_env()) as client:
				native = self._get_native(client.containers, self._id)

				if native is not None:
					with suppress(NotFound):
						if native.attrs['State']['Running']:
							native.stop()

						native.remove(force=False, v=False)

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

	# Acquire a native execution independently of the calling application's lifetime.
	# ----------------------------------------------------------------------
	async def start(self) -> a.Future:
		if self._thread is None:
			self._thread = a.Thread(daemon=True)

		return await super().start()

	# Execute a command inside this container without blocking the calling thread.
	# ----------------------------------------------------------------------
	async def execute(
		self,
		cmd : str | list[str],  # Command and arguments inside this instance.
		**options               # Native buffered Docker exec options.
	) -> ExecResult:
		return await a.run_in_thread(self._execute, cmd, **options)

	# Stop the selected execution environment and remove only its container.
	# ----------------------------------------------------------------------
	async def stop(self) -> a.Future | None:
		lifetime_future = await super().stop()
		await a.run_in_thread(self._stop)

		return lifetime_future
