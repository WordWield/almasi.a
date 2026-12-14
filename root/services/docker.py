# ==============================================================================
# DOCKER SERVICE
# ==============================================================================
# PURPOSE:
# Manage independent Docker containers and read their native output records.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: SDK execution and translation of timestamped output into Log records.
# Delegates: Container identity, lifecycle, state and retention to Docker.
# ==============================================================================

from __future__ import annotations

from contextlib import closing
from datetime   import datetime
from functools  import partial
from math       import floor, isfinite

import docker
from docker.errors            import NotFound
from docker.models.containers import Container, ContainerCollection

from almasi import a


class Docker(a.Singleton):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Open a short-lived SDK connection on the operation's worker.
	# ----------------------------------------------------------------------
	def _invoke(self, operation, *args, container=None, **options):
		with closing(docker.from_env()) as client:
			target = client.containers

			if container is not None:
				target = target.get(container)

			result = operation(target, *args, **options)

		return result

	# Keep blocking SDK calls off the caller's execution destination.
	# ----------------------------------------------------------------------
	async def _run(self, operation, *args, **options):
		worker = a.Thread()
		worker.start()

		try:
			result = await worker.run(partial(self._invoke, operation, *args, **options)).aget_result()
		finally:
			await worker.astop()

		return result

	# Preserve Docker's original timestamps and the selected output stream.
	# ----------------------------------------------------------------------
	def _read_log(self, container, since, stdout):
		if since is None or (type(since) in (int, float) and isfinite(since)):
			if not container.attrs['Config']['Tty']:
				lower  = floor(since) if since is not None and since >= 1 else None
				output = container.logs(stdout=stdout, stderr=not stdout, timestamps=True, since=lower)
				result = []
				lines  = output.split(b'\n')

				for index, line in enumerate(lines):
					if line:
						stamp, text = line.split(b' ', 1)
						seconds, dot, fraction = stamp.removesuffix(b'Z').partition(b'.')
						timestamp = datetime.fromisoformat(seconds.decode() + '+00:00').timestamp()

						if dot:
							timestamp += float(b'0.' + fraction)

						if since is None or timestamp >= since:
							if index < len(lines) - 1:
								text += b'\n'

							result.append((timestamp, text.decode('utf-8', errors='replace')))
			else:
				raise ValueError('Docker TTY combines stdout and stderr')
		else:
			raise ValueError('since must be a finite Unix timestamp or None')

		return result

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Provision one container without starting it or pulling an image.
	# ----------------------------------------------------------------------
	async def create(
		self,
		name  : str,  # Container name.
		image : str,  # Existing image reference.
		**options     # Native Docker SDK container creation options.
	) -> str:
		if not options.get('tty'):
			container = await self._run(ContainerCollection.create, image, name=name, **options)
		else:
			raise ValueError('Docker TTY combines stdout and stderr')

		return container.id

	# Start the selected native container.
	# ----------------------------------------------------------------------
	async def start(
		self,
		name : str  # Container name or ID.
	) -> None:
		await self._run(Container.start, container=name)

	# Request Docker's graceful stop and wait for its response.
	# ----------------------------------------------------------------------
	async def stop(
		self,
		name : str  # Container name or ID.
	) -> None:
		await self._run(Container.stop, container=name)

	# Remove a stopped container without forcing termination or removing volumes.
	# ----------------------------------------------------------------------
	async def delete(
		self,
		name : str  # Container name or ID.
	) -> None:
		await self._run(Container.remove, container=name, force=False, v=False)

	# Return a fresh inspection snapshot, or None for a missing container.
	# ----------------------------------------------------------------------
	async def get(
		self,
		name : str  # Container name or ID.
	) -> dict | None:
		try:
			container = await self._run(ContainerCollection.get, name)
			result    = container.attrs
		except NotFound:
			result = None

		return result

	# Discover running and stopped containers through Docker's label filter.
	# ----------------------------------------------------------------------
	async def list(
		self,
		labels : dict[str, str] | list[str] | str | None = None  # Native label selection.
	) -> list[dict]:
		if isinstance(labels, dict):
			labels = [f'{key}={value}' for key, value in labels.items()]

		filters    = {'label': labels} if labels else None
		containers = await self._run(ContainerCollection.list, all=True, filters=filters)

		return [container.attrs for container in containers]

	# Expose the authoritative Docker State snapshot without a state mirror.
	# ----------------------------------------------------------------------
	async def get_state(
		self,
		name : str  # Container name or ID.
	) -> dict | None:
		container = await self.get(name)

		return container['State'] if container is not None else None

	# Read the retained standard output as timestamped text records.
	# ----------------------------------------------------------------------
	async def get_stdout(
		self,
		name  : str,                 # Container name or ID.
		since : float | None = None  # Inclusive Unix timestamp in seconds.
	) -> list[tuple[float, str]]:
		return await self._run(self._read_log, since, True, container=name)

	# Read the retained diagnostic output through the same Log contract.
	# ----------------------------------------------------------------------
	async def get_stderr(
		self,
		name  : str,                 # Container name or ID.
		since : float | None = None  # Inclusive Unix timestamp in seconds.
	) -> list[tuple[float, str]]:
		return await self._run(self._read_log, since, False, container=name)
