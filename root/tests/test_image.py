# ==============================================================================
# TEST IMAGE
# ==============================================================================
# PURPOSE:
# Verify explicit native image acquisition and non-forced removal.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Image contract acceptance and disposable Engine fixtures.
# Delegates: Native image operations to Image and Docker Engine.
# ==============================================================================

import os
import tempfile
from unittest.mock import Mock, patch
from uuid import uuid4

import docker
from docker.errors import APIError, ImageNotFound

from almasi import a


class TestImage(a.Tester):

	_IMAGE = 'python:3.11-slim'    # Public image for native acquisition.
	_FLAG  = 'ALMASI_TEST_DOCKER'  # Enable actual Engine integration.

	# Verify local lookup, native errors, explicit acquisition and normal removal.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_operations(cls):
		client = Mock()
		native = Mock(id='sha256:' + 'a' * 64)
		client.images.get.side_effect = [ImageNotFound('missing'), native]
		client.images.pull.return_value = native
		client.images.build.return_value = (native, iter(()))

		with patch.object(docker, 'from_env', return_value=client):
			assert await a.Image.get(cls._IMAGE) is None
			assert not client.images.pull.called
			assert await a.Image.get(cls._IMAGE) == native.id
			assert await a.Image.pull(cls._IMAGE, auth_config={'username': '', 'password': ''}) == native.id
			assert await a.Image.build('/context', tag='example') == native.id
			await a.Image.destroy(native.id)
			client.images.remove.assert_called_once_with(native.id)
			error = APIError('native removal conflict')
			client.images.remove.side_effect = error
			try:
				await a.Image.destroy(native.id)
			except APIError as actual:
				assert actual is error
			else:
				assert False, 'Native removal errors must propagate'

	# Verify the actual Engine builds, resolves and removes a disposable image.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_engine(cls):
		base = await a.Image.pull(cls._IMAGE)
		assert await a.Image.get(base) == base

		with tempfile.TemporaryDirectory() as directory:
			with open(os.path.join(directory, 'Dockerfile'), 'w') as file:
				file.write('FROM scratch\nLABEL almasi.test=' + uuid4().hex + '\n')

			image = await a.Image.build(directory, tag='almasi-image-test:' + uuid4().hex)
			try:
				assert await a.Image.get(image) == image
			finally:
				await a.Image.destroy(image)

			assert await a.Image.get(image) is None

	# Execute through the native Core runner.
	# ----------------------------------------------------------------------
	@classmethod
	def test_operations(cls):
		worker_thread = a.Thread()
		worker_thread.start()

		try:
			worker_thread.run(cls._verify_operations).get_result(timeout=10)
		finally:
			worker_thread.stop()

	# Exercise the real Engine only in the native Docker CI environment.
	# ----------------------------------------------------------------------
	@classmethod
	def test_engine(cls):
		if os.environ.get(cls._FLAG) == '1':
			worker_thread = a.Thread()
			worker_thread.start()
			try:
				worker_thread.run(cls._verify_engine).get_result(timeout=180)
			finally:
				worker_thread.stop()
