# ==============================================================================
# CONTAINER
# ==============================================================================
# PURPOSE:
# Represent one independent Docker execution environment.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Launch configuration, instance identity and managed child membership.
# Delegates: Physical lifecycle, state and command execution to Docker Engine.
# ==============================================================================

from contextlib import closing, suppress
from threading  import Lock

import docker
from docker.errors            import NotFound
from docker.models.containers import ExecResult

from almasi import a


class Container(a.Module):

	_AUTO_REMOVE_ERROR = 'Automatic removal cannot guarantee volume preservation'  # Explain unsafe removal.

	_processes     = {}      # Live children partitioned by immutable container ID.
	_processes_lock = Lock()  # Serialize membership across handles.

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

	# Acquire a running environment or replace a stopped native leftover.
	# ----------------------------------------------------------------------
	def _start(self):
		if self._id is None:
			if not self._options.get('auto_remove'):
				with closing(docker.from_env()) as client:
					native = self._get_native(client.containers, self._name, self._options.get('labels'))

					if native is not None and not native.attrs['State']['Running']:
						native.remove(force=False, v=False)
						native = None

					if native is None:
						native = client.containers.create(self._image, name=self._name, **self._options)

					self._id = native.id

					if not native.attrs['State']['Running']:
						native.start()
			else:
				raise ValueError(Container._AUTO_REMOVE_ERROR)
		else:
			raise RuntimeError('Container instance has already been acquired')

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

	# Expose the current managed children of this native instance.
	# ----------------------------------------------------------------------
	@property
	def processes(self) -> dict[str, a.Process]:
		with Container._processes_lock:
			return dict(Container._processes.get(self._id, {}))

	# Reserve a unique process name before the child is launched.
	# ----------------------------------------------------------------------
	def register_process(
		self,
		name : str,        # Process name in this environment.
		proc : a.Process   # Actual Process instance owned by this environment.
	) -> None:
		if self._id is not None:
			with Container._processes_lock:
				processes = Container._processes.setdefault(self._id, {})
				if name not in processes:
					processes[name] = proc
				else:
					raise ValueError('Process name is already registered')
		else:
			raise RuntimeError('Container has not been acquired')

	# Withdraw a child after failed launch or confirmed completion.
	# ----------------------------------------------------------------------
	def unregister_process(
		self,
		name: str  # Previously registered process name.
	) -> None:
		with Container._processes_lock:
			processes = Container._processes[self._id]
			del processes[name]
			if not processes:
				del Container._processes[self._id]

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

	# Acquire a live instance, provisioning an environment if necessary.
	# ----------------------------------------------------------------------
	async def start(self) -> None:
		await a.run_in_thread(self._start)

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
	async def stop(self) -> None:
		await a.run_in_thread(self._stop)
