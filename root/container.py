# ==============================================================================
# CONTAINER
# ==============================================================================
# PURPOSE:
# Represent one independent Docker execution environment.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Launch configuration and the identity of the selected instance.
# Delegates: Native lifecycle and inspection to the existing Docker API.
# ==============================================================================

from docker.errors import NotFound

from almasi import a


class Container(a.Module):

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
		native = await a.services.Docker.get(name)
		result = None

		if native is not None and native['State']['Running']:
			result     = cls(native['Name'].lstrip('/'), native['Image'])
			result._id = native['Id']

		return result

	# Acquire a live instance, provisioning an environment if necessary.
	# ----------------------------------------------------------------------
	async def start(self) -> None:
		docker = a.services.Docker

		if self._id is None:
			if not self._options.get('auto_remove'):
				native = await docker.get(self._name)

				if native is not None and not native['State']['Running']:
					await docker.delete(native['Id'])
					native = None

				if native is None:
					self._id = await docker.create(self._name, self._image, **self._options)
					await docker.start(self._id)
				else:
					self._id = native['Id']
			else:
				raise ValueError('Automatic removal cannot guarantee volume preservation')
		else:
			raise RuntimeError('Container instance has already been acquired')

	# Stop the selected execution environment and remove only its container.
	# ----------------------------------------------------------------------
	async def stop(self) -> None:
		if self._id is not None:
			docker = a.services.Docker
			native = await docker.get(self._id)

			if native is not None:
				try:
					if native['State']['Running']:
						await docker.stop(self._id)

					await docker.delete(self._id)
				except NotFound:
					if await docker.get(self._id) is not None:
						raise
