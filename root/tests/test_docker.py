# ==============================================================================
# TEST DOCKER
# ==============================================================================
# PURPOSE:
# Verify the Core Docker service against a real Docker Engine.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Disposable container fixtures and native lifecycle assertions.
# Delegates: Docker operations to the service and native Docker SDK.
# ==============================================================================

import os
import tempfile
import time

from contextlib import closing
from uuid       import uuid4

import docker
from docker.errors import APIError, NotFound

import almasi
from almasi import a


class TestDocker(a.Tester):

	_IMAGE = 'python:3.11-slim'           # Real Linux Python environment for integration.
	_FLAG  = 'ALMASI_TEST_DOCKER'          # Opt in to real Engine operations.
	_LABEL = 'almasi.test.docker'         # Unique test-owned container selection.

	_SOURCE = '''import os
import signal
import sys
import time

def stop(signum, frame):
	sys.exit(7)

signal.signal(signal.SIGTERM, stop)
open('/tmp/ready', 'w').close()
while True:
	time.sleep(0.05)
'''  # Native graceful termination.

	_APP_SOURCE = '''import sys
from almasi import a

application = a.extend('probe')
child = a.Process('petal', [sys.executable, '-c',
	'import sys; print("petal"); print("diagnostic", file=sys.stderr)'])
child.start()
assert child.wait(timeout=10) == 0
assert ''.join(text for _, text in child.stdout.read()) == 'petal\\n'
assert ''.join(text for _, text in child.stderr.read()) == 'diagnostic\\n'
'''  # Actual application and its child Process retain their existing Log contract.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Verify actual SDK failures without a replacement state registry.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_lifecycle(cls, name):
		service = a.services.Docker
		labels  = {cls._LABEL: name}

		assert await service.get(name) is None
		assert await service.get_state(name) is None

		identifier = await service.create(
			name, cls._IMAGE, command=['python', '-u', '-c', cls._SOURCE],
			labels=labels, tty=True,
			healthcheck={
				'test'     : ['CMD', 'python', '-c', 'import os; assert os.path.exists("/tmp/ready")'],
				'interval' : 100000000,
				'timeout'  : 1000000000,
				'retries'  : 3
			}
		)

		try:
			assert (await service.get(name))['Id'] == identifier
			assert (await service.get_state(name))['Status'] == 'created'
			assert [item['Id'] for item in await service.list(labels)] == [identifier]
			await service.start(name)

			deadline = time.monotonic() + 20

			while (await service.get_state(name))['Health']['Status'] != 'healthy':
				assert time.monotonic() < deadline
				await a.Thread.get_current().run(time.monotonic, delay=0.05).aget_result()

			assert (await service.get_state(name))['Running']

			try:
				await service.delete(name)
			except APIError as error:
				assert error.status_code == 409
			else:
				assert False, 'Removing a running container must fail'

			await service.stop(name)
			state = await service.get_state(name)
			assert state['Status'] == 'exited' and state['ExitCode'] == 7
			assert [item['Id'] for item in await service.list(labels)] == [identifier]

			with closing(docker.from_env()) as client:
				native = client.containers.get(identifier)
				assert state == native.attrs['State']

			await service.delete(name)
			assert await service.get(name) is None
			assert await service.get_state(name) is None
			assert await service.list(labels) == []

			print('PASS Docker lifecycle, native state and TTY options', flush=True)
		finally:
			with closing(docker.from_env()) as client:
				try:
					client.containers.get(identifier).remove(force=True, v=False)
				except NotFound:
					assert await service.get(name) is None

	# Verify native Almasi Process logging inside an actual container.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_application(cls, name, directory):
		service = a.services.Docker
		core    = os.path.dirname(a.__path__)
		loader  = os.path.dirname(almasi.__file__)

		os.mkdir(os.path.join(directory, 'root'))

		with open(os.path.join(directory, 'probe.py'), 'w') as file:
			file.write(cls._APP_SOURCE)

		identifier = await service.create(
			name, cls._IMAGE,
			command=['sh', '-c', 'cp -a /probe /tmp/application && exec python -u /tmp/application/probe.py'],
			environment={'PYTHONPATH': '/loader', 'ALMASI_PATH': '/libs', 'PYTHONDONTWRITEBYTECODE': '1'},
			volumes={
				core:      {'bind': '/libs/almasi.a', 'mode': 'ro'},
				loader:    {'bind': '/loader/almasi', 'mode': 'ro'},
				directory: {'bind': '/probe',        'mode': 'ro'}
			}
		)

		try:
			await service.start(name)
			deadline = time.monotonic() + 150
			state    = await service.get_state(name)

			while state['Running']:
				assert time.monotonic() < deadline
				await a.Thread.get_current().run(time.monotonic, delay=0.1).aget_result()
				state = await service.get_state(name)

			assert state['ExitCode'] == 0
			await service.delete(name)

			print('PASS real Almasi application and native child Process logs inside Docker', flush=True)
		finally:
			with closing(docker.from_env()) as client:
				try:
					client.containers.get(identifier).remove(force=True, v=False)
				except NotFound:
					assert await service.get(name) is None

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Resolve the canonical service without needing a running Docker daemon.
	# ----------------------------------------------------------------------
	@classmethod
	def test_identity(cls):
		service = a.services.Docker
		assert service is a.services.Docker

		for name in ('create', 'start', 'stop', 'delete', 'get', 'list', 'get_state'):
			assert callable(getattr(service, name))

		assert not hasattr(type(service), 'get_stdout')
		assert not hasattr(type(service), 'get_stderr')

	# Run real Docker integration only where the environment explicitly owns the Engine.
	# ----------------------------------------------------------------------
	@classmethod
	def test_engine(cls):
		if os.environ.get(cls._FLAG) == '1':
			with closing(docker.from_env()) as client:
				client.images.pull(cls._IMAGE)
				print('Docker Engine', client.version()['Version'], 'SDK', docker.__version__, flush=True)

			worker = a.Thread()
			worker.start()
			name = 'almasi-docker-' + uuid4().hex

			try:
				worker.run(cls._verify_lifecycle, name).get_result(timeout=120)

				with tempfile.TemporaryDirectory() as directory:
					worker.run(cls._verify_application, name, directory).get_result(timeout=200)
			finally:
				worker.stop()
		else:
			print('SKIP Docker Engine integration; set ' + cls._FLAG + '=1', flush=True)
