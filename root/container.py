# ==============================================================================
# CONTAINER
# ==============================================================================
# PURPOSE:
# Represent one independent Docker execution environment.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Launch configuration and the identity of the selected instance.
# Delegates: Physical lifecycle and state to Docker Engine.
# ==============================================================================

from contextlib import closing, suppress

import docker
from docker.errors import NotFound

from almasi import a


class Container(a.Module):

	_AUTO_REMOVE_ERROR = 'Automatic removal cannot guarantee volume preservation'  # Explain unsafe removal.

	processes = a.Process.processes  # Share the supervising interpreter's live named children.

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

	# Resolve only native instances whose removal can preserve volumes.
	# ----------------------------------------------------------------------
	@classmethod
	def _get_native(cls, containers, identifier):
		try:
			native = containers.get(identifier)
		except NotFound:
			native = None

		if native is None or not native.attrs['HostConfig']['AutoRemove']:
			result = native
		else:
			raise ValueError(cls._AUTO_REMOVE_ERROR)

		return result

	# Bind a handle to a running instance without retaining a native connection.
	# ----------------------------------------------------------------------
	@classmethod
	def _find(cls, name):
		with closing(docker.from_env()) as client:
			native = cls._get_native(client.containers, name)
			result = None

			if native is not None and native.attrs['State']['Running']:
				result     = cls(native.name, native.attrs['Image'])
				result._id = native.id

		return result

	# Acquire a running environment or replace a stopped native leftover.
	# ----------------------------------------------------------------------
	def _start(self):
		if self._id is None:
			if not self._options.get('auto_remove'):
				with closing(docker.from_env()) as client:
					native = self._get_native(client.containers, self._name)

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

	# Find a live instance without provisioning or starting anything.
	# ----------------------------------------------------------------------
	@classmethod
	async def get(
		cls,
		name: str  # Logical Docker container name.
	) -> 'Container | None':
		return await a.run_in_thread(cls._find, name)

	# Acquire a live instance, provisioning an environment if necessary.
	# ----------------------------------------------------------------------
	async def start(self) -> None:
		await a.run_in_thread(self._start)

	# Stop the selected execution environment and remove only its container.
	# ----------------------------------------------------------------------
	async def stop(self) -> None:
		await a.run_in_thread(self._stop)
