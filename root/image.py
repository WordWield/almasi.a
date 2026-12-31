# ==============================================================================
# IMAGE
# ==============================================================================
# PURPOSE:
# Acquire and remove native Docker images independently of their consumers.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Explicit image acquisition and removal.
# Delegates: Image identity, storage and removal constraints to Docker Engine.
# ==============================================================================

from contextlib import closing

import docker
from docker.errors import ImageNotFound

from almasi import a


class Image(a.Module):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Execute a native image operation with a worker-owned Engine connection.
	# ----------------------------------------------------------------------
	@staticmethod
	def _invoke(operation, *args, **options):
		with closing(docker.from_env()) as client:
			return getattr(client.images, operation)(*args, **options)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Resolve an already available local image without acquiring it.
	# ----------------------------------------------------------------------
	@classmethod
	async def get(
		cls,
		reference : str  # Native image ID, tag or digest.
	) -> str | None:
		try:
			image = await a.run_in_thread(cls._invoke, 'get', reference)
			result = image.id
		except ImageNotFound:
			result = None

		return result

	# Acquire exactly one image from a registry and return its immutable ID.
	# ----------------------------------------------------------------------
	@classmethod
	async def pull(
		cls,
		reference : str,  # Native registry reference.
		**options         # Native single-image pull options.
	) -> str:
		if not options.get('all_tags'):
			image = await a.run_in_thread(cls._invoke, 'pull', reference, **options)
		else:
			raise ValueError('Expected a single image reference')

		return image.id

	# Build an image from a native Docker build context.
	# ----------------------------------------------------------------------
	@classmethod
	async def build(
		cls,
		path : str,  # Local build context directory.
		**options    # Native Docker build options.
	) -> str:
		image, _ = await a.run_in_thread(cls._invoke, 'build', path=path, **options)

		return image.id

	# Remove the saved image subject to native Engine constraints.
	# ----------------------------------------------------------------------
	@classmethod
	async def destroy(
		cls,
		image : str  # Native image ID.
	) -> None:
		await a.run_in_thread(cls._invoke, 'remove', image)
