# ==============================================================================
# TEST CONTAINER
# ==============================================================================
# PURPOSE:
# Verify native container identity, lifecycle and external data preservation.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Disposable native integration fixtures and assertions.
# Delegates: Lifecycle to Container and fixture inspection to Docker Engine.
# ==============================================================================

import os
import tempfile
import time
from contextlib import closing
from uuid       import uuid4

import docker
from docker.errors import NotFound

import almasi
from almasi import a


class TestContainer(a.Tester):

	_IMAGE   = 'python:3.11-slim'                                     # Existing integration image.
	_FLAG    = 'ALMASI_TEST_DOCKER'                                   # Enable real Engine integration.
	_COMMAND = ['python', '-u', '-c', 'import time; time.sleep(600)']  # Keep fixtures alive.
	_APP_SOURCE = '''import sys
from almasi import a

application = a.extend('probe')
child = a.Process('petal', [sys.executable, '-c',
	'import sys; print("petal"); print("diagnostic", file=sys.stderr)'])
child.start()
assert child.wait(timeout=10) == 0
assert ''.join(text for _, text in child.stdout.read()) == 'petal\\n'
assert ''.join(text for _, text in child.stderr.read()) == 'diagnostic\\n'

import json
import os
import time

child_source = (
	'import json,os,subprocess,sys; '
	'children = [subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], '
	'start_new_session=separate) for separate in (False, True)]; '
	'print(json.dumps([os.getpid(), [p.pid for p in children], '
	'os.environ.get("DISCOVERY_INHERITED"), os.environ.get("DISCOVERY_EXPLICIT"), '
	'os.environ["ALMASI_PROCESS_NAME"]]), flush=True); '
	'sys.stdin.read(); '
	'[p.terminate() for p in children]; [p.wait() for p in children]'
)
explicit = {'DISCOVERY_EXPLICIT': 'explicit', 'ALMASI_PROCESS_NAME': 'wrong'}
processes = {
	'metadata-implicit': a.Process('metadata-implicit', [sys.executable, '-c', child_source]),
	'metadata-explicit': a.Process('metadata-explicit', [sys.executable, '-c', child_source], env=explicit)
}
records = {}
try:
	for name, process in processes.items():
		process.start()
		deadline = time.monotonic() + 15
		line = ''
		while not line.endswith('\\n'):
			assert time.monotonic() < deadline
			time.sleep(0.02)
			line = ''.join(text for _, text in process.stdout.read())
		records[name] = json.loads(line)
	assert records['metadata-implicit'][2:] == ['inherited', None, 'metadata-implicit']
	assert records['metadata-explicit'][2:] == [None, 'explicit', 'metadata-explicit']
	assert explicit == {'DISCOVERY_EXPLICIT': 'explicit', 'ALMASI_PROCESS_NAME': 'wrong'}
	assert 'ALMASI_PROCESS_NAME' not in os.environ
	with open('/tmp/discovery-pending.json', 'w') as file:
		json.dump(records, file)
	os.replace('/tmp/discovery-pending.json', '/tmp/discovery-ready.json')
	deadline = time.monotonic() + 40
	while not os.path.exists('/tmp/discovery-done'):
		assert time.monotonic() < deadline
		time.sleep(0.05)
finally:
	for process in processes.values():
		process.stdin.close()
		assert process.wait(timeout=10) == 0

for pid, _, _, _, _ in records.values():
	assert not os.path.exists('/proc/' + str(pid))
for process in processes.values():
	assert process.state.load()['status'] == 'exited'
print('PASS managed children exited; retained state is not live membership', flush=True)
'''  # Native Process logging and live discovery fixture.

	_DISCOVERY_SOURCE = '''import glob
import json
import os
import time

deadline = time.monotonic() + 25
while not os.path.exists('/tmp/discovery-ready.json'):
	assert time.monotonic() < deadline
	time.sleep(0.05)

with open('/tmp/discovery-ready.json') as file:
	expected = json.load(file)

tagged = {}
for path in glob.glob('/proc/[0-9]*/environ'):
	try:
		with open(path, 'rb') as file:
			fields = file.read().split(b'\\0')
		pid = int(path.split('/')[2])
		for field in fields:
			if field.startswith(b'ALMASI_PROCESS_NAME='):
				tagged[pid] = field.split(b'=', 1)[1].decode()
	except (FileNotFoundError, ProcessLookupError, PermissionError):
		assert path not in ['/proc/' + str(record[0]) + '/environ' for record in expected.values()]

leaders = {}
known = {}
for pid, name in tagged.items():
	if os.getsid(pid) == pid:
		leaders[pid] = name
	path = '/tmp/application/root/processes/' + name + '/' + str(pid) + '/state.json'
	if os.path.isfile(path):
		with open(path) as file:
			if json.load(file)['status'] == 'running':
				known[pid] = name

managed = {record[0]: name for name, record in expected.items()}
inherited = {pid: name for name, record in expected.items() for pid in record[1]}
assert tagged == {**managed, **inherited}, tagged
assert leaders == {**managed, **{record[1][1]: name for name, record in expected.items()}}, leaders
assert known == managed, known
print('PASS Docker exec /proc: ' + json.dumps({
	'managed': managed, 'inherited': inherited, 'session_leaders': leaders, 'state_matches': known
}, sort_keys=True), flush=True)
open('/tmp/discovery-done', 'w').close()
'''  # Inspect only managed-name metadata in the native PID namespace.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Exercise the actual instance lifecycle against a disposable Engine fixture.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_lifecycle(cls, name, directory):
		container = a.Container(
			name, cls._IMAGE,
			command = cls._COMMAND,
			volumes = {directory: {'bind': '/external', 'mode': 'rw'}}
		)
		assert await a.Container.get(name) is None

		try:
			await container.start()
			identifier = container.id
			assert identifier is not None

			found = await a.Container.get(name)
			assert isinstance(found, a.Container)
			assert found.id == identifier and found.name == name

			acquired = a.Container(name, cls._IMAGE)
			await acquired.start()
			assert acquired.id == identifier

			await found.stop()
			assert await a.Container.get(name) is None
			with closing(docker.from_env()) as client:
				try:
					client.containers.get(identifier)
				except NotFound:
					assert (await a.Container.get(name)) is None
				else:
					assert False, 'Physical container was not removed'

			replacement = a.Container(name, cls._IMAGE, command=cls._COMMAND)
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

	# Reject auto-removing instances on both acquisition paths without stopping them.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_auto_remove(cls, name):
		with closing(docker.from_env()) as client:
			native = client.containers.run(cls._IMAGE, name=name, command=cls._COMMAND,
				detach=True, auto_remove=True, volumes=['/anonymous'])

			try:
				for operation in (a.Container.get(name), a.Container(name, cls._IMAGE).start()):
					try:
						await operation
					except ValueError:
						native.reload()
						assert native.attrs['State']['Running']
					else:
						assert False, 'Auto-removing container was acquired'
			finally:
				native.stop()

	# Verify that an actual Almasi application retains native child Process logs.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_application(cls, name, directory):
		core   = os.path.dirname(a.__path__)
		loader = os.path.dirname(almasi.__file__)

		os.mkdir(os.path.join(directory, 'root'))

		with open(os.path.join(directory, 'probe.py'), 'w') as file:
			file.write(cls._APP_SOURCE)

		container = a.Container(
			name, cls._IMAGE,
			command=['sh', '-c', 'cp -a /probe /tmp/application && exec python -u /tmp/application/probe.py'],
			environment={
				'PYTHONPATH': '/loader', 'ALMASI_PATH': '/libs',
				'PYTHONDONTWRITEBYTECODE': '1', 'DISCOVERY_INHERITED': 'inherited'
			},
			volumes={
				core:      {'bind': '/libs/almasi.a', 'mode': 'ro'},
				loader:    {'bind': '/loader/almasi', 'mode': 'ro'},
				directory: {'bind': '/probe',        'mode': 'ro'}
			}
		)

		try:
			await container.start()
			deadline = time.monotonic() + 150

			with closing(docker.from_env()) as client:
				native = client.containers.get(container.id)

				observed = native.exec_run(['python', '-c', cls._DISCOVERY_SOURCE])
				assert observed.exit_code == 0, observed.output.decode()
				print(observed.output.decode(), flush=True)

				while native.attrs['State']['Running']:
					assert time.monotonic() < deadline
					await a.sleep(0.1)
					native.reload()

				output = native.logs().decode()
				assert native.attrs['State']['ExitCode'] == 0, output
				assert 'PASS managed children exited; retained state is not live membership' in output
				print('PASS managed children exited; retained state is not live membership', flush=True)
		finally:
			await container.stop()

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
		assert not hasattr(a.services, 'Docker')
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
					worker.run(cls._verify_auto_remove, name + '-auto').get_result(timeout=120)

				with tempfile.TemporaryDirectory() as directory:
					worker.run(cls._verify_application, name + '-app', directory).get_result(timeout=200)
			finally:
				worker.stop()
		else:
			print('SKIP Container Engine integration; set ' + cls._FLAG + '=1', flush=True)
