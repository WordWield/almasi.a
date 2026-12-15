# ==============================================================================
# TEST CONTAINER
# ==============================================================================
# PURPOSE:
# Verify native container identity, lifecycle and external data preservation.
# ==============================================================================

import os
import tempfile

from contextlib import closing
from uuid       import uuid4

import docker
from docker.errors import NotFound

from almasi import a


class TestContainer(a.Tester):

	_IMAGE = 'python:3.11-slim'  # Existing integration image.
	_FLAG  = 'ALMASI_TEST_DOCKER' # Enable real Engine integration.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Exercise the actual instance lifecycle against a disposable Engine fixture.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_lifecycle(cls, name, directory):
		command   = ['python', '-u', '-c', 'import time; time.sleep(600)']
		container = a.Container(
			name, cls._IMAGE,
			command=command,
			volumes={directory: {'bind': '/external', 'mode': 'rw'}}
		)
		assert await a.Container.get(name) is None

		try:
			await container.start()
			identifier = container.id
			assert identifier is not None

			found = await a.Container.get(name)
			assert isinstance(found, a.Container)
			assert found.id == identifier and found.name == name

			await found.stop()
			assert await a.Container.get(name) is None
			assert await a.services.Docker.get(identifier) is None

			replacement = a.Container(name, cls._IMAGE, command=command)
			await replacement.start()

			try:
				assert replacement.id != identifier
				await container.stop()
				assert (await a.Container.get(name)).id == replacement.id
			finally:
				await replacement.stop()

			with open(os.path.join(directory, 'sentinel'), 'r') as file:
				assert file.read() == 'preserved'
		finally:
			with closing(docker.from_env()) as client:
				try:
					client.containers.get(name).remove(force=True, v=False)
				except NotFound:
					assert await a.Container.get(name) is None

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Verify that the entity is resolved natively without contacting an Engine.
	# ----------------------------------------------------------------------
	@classmethod
	def test_identity(cls):
		container = a.Container('example', cls._IMAGE)

		assert type(container) is a.Container
		assert isinstance(container, a.Module)
		assert not isinstance(container, a.Singleton)
		assert container.name == 'example'
		assert container.id is None
		assert not any(hasattr(a.Container, name) for name in (
			'create', 'delete', 'list', 'get_current', 'get_state', 'is_running', 'run'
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
			finally:
				worker.stop()
		else:
			print('SKIP Container Engine integration; set ' + cls._FLAG + '=1', flush=True)
