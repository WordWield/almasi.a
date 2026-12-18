# ==============================================================================
# PROCESS
# ==============================================================================
# PURPOSE:
# Own a child process and expose its output and lifecycle as live resources.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Launch, pipe draining, termination and completion.
# Delegates: OS execution to subprocess; container membership to Container.
# History and notifications belong to the existing resources.
# ==============================================================================

import codecs
import os
import signal
import subprocess
import sys
from functools import partial
from io        import TextIOWrapper
from threading import Lock, Thread, current_thread
from typing    import BinaryIO, Callable
from uuid      import uuid4


class Process:

	_CHUNK_SIZE = 65536  # Maximum pipe read size.
	_READY = b'ready\n'  # Control connection confirms child creation.
	_CONTAINER_PARENT = '''
import ctypes, os, select, signal, socket, subprocess, sys

path, *command = sys.argv[1:]
parent = os.getpid()

def protect_child():
	if ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0):
		raise OSError(ctypes.get_errno(), 'Cannot protect child lifetime')
	if os.getppid() != parent:
		os.kill(os.getpid(), signal.SIGKILL)

os.mkdir(path, 0o700)
try:
	with socket.socket(socket.AF_UNIX) as server:
		server.bind(path + '/control')
		server.settimeout(10)
		server.listen(1)
		child = subprocess.Popen(command, preexec_fn=protect_child, start_new_session=True)
		try:
			connection, _ = server.accept()
			with connection:
				connection.sendall(b'ready\\n')
				while child.poll() is None:
					if select.select([connection], [], [], 0.05)[0]:
						signals = connection.recv(4096)
						if signals:
							for sig in signals:
								child.send_signal(sig)
						else:
							child.kill()
							break
				connection.sendall(str(child.wait()).encode() + b'\\n')
		finally:
			if child.poll() is None:
				child.kill()
			child.wait()
finally:
	os.unlink(path + '/control')
	os.rmdir(path)
'''  # Own the actual child and deliver signals without exposing its PID.
	_CONTAINER_CONTROL = '''
import os, select, socket, sys, time

with socket.socket(socket.AF_UNIX) as connection:
	deadline = time.monotonic() + 10
	connected = False
	while not connected:
		try:
			connection.connect(sys.argv[1] + '/control')
			connected = True
		except (FileNotFoundError, ConnectionRefusedError):
			if time.monotonic() >= deadline:
				raise
			time.sleep(0.05)

	inputs = [connection, 0]
	while True:
		for source in select.select(inputs, [], [])[0]:
			if source is connection:
				data = connection.recv(4096)
				if not data:
					sys.exit(0)
				sys.stdout.buffer.write(data)
				sys.stdout.buffer.flush()
			else:
				data = os.read(0, 4096)
				if data:
					connection.sendall(data)
				else:
					connection.shutdown(socket.SHUT_WR)
					inputs.remove(0)
'''  # Relay one control connection independently of the child's data pipes.

	processes = {}  # Live named children owned by this interpreter.

	_instances_lock = Lock()  # Serialize publication and withdrawal.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Keep the launch configuration until an OS process has an identity.
	# ----------------------------------------------------------------------
	def __init__(
		self,
		name       : str,                                 # Logical process name.
		command    : str | list[str] | tuple[str, ...],   # Executable and arguments.
		cwd        : str | None                  = None,  # Child working directory.
		env        : dict[str, str] | None       = None,  # Child environment.
		filter_log : Callable[[str], str] | None = None,  # Transform each captured line before logging.
		container  : 'Container | None'          = None   # Acquired execution environment, or local execution.
	):
		if isinstance(name, str) and name not in ('', '.', '..') and os.path.basename(name) == name:
			self._name = name
		else:
			raise ValueError('Process name must be a single directory name')

		if filter_log is None or callable(filter_log):
			self._filter_log = filter_log
		else:
			raise TypeError('filter_log must be callable or None')

		self._command   = command
		self._cwd       = cwd
		self._env       = env
		self._container = container

		self._directory = None
		self._stdout    = None
		self._stderr    = None
		self._state     = None

		self._process    = None
		self._control    = None
		self._returncode = None
		self._monitor    = None
		self._readers    = ()
		self._errors     = []
		self._start_lock = Lock()

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Reserve the name in the environment that owns this execution.
	# ----------------------------------------------------------------------
	def _register(self):
		if self._container is None:
			with Process._instances_lock:
				if self._name not in Process.processes:
					Process.processes[self._name] = self
				else:
					raise ValueError('Process name is already registered')
		else:
			self._container.register_process(self._name, self)

	# Release the reserved name when launch fails or the actual child exits.
	# ----------------------------------------------------------------------
	def _unregister(self):
		if self._container is None:
			with Process._instances_lock:
				del Process.processes[self._name]
		else:
			self._container.unregister_process(self._name)

	# Start the native data process and, for Docker, its independent control connection.
	# ----------------------------------------------------------------------
	def _launch(self):
		command = self._command
		cwd     = self._cwd
		env     = self._env

		if self._container is not None:
			prefix = ['docker', 'exec', '-i']
			if cwd is not None:
				prefix += ['-w', cwd]
			for key, value in (env or {}).items():
				prefix += ['-e', f'{key}={value}']

			identifier = self._container.id
			path       = '/tmp/almasi-' + uuid4().hex
			args       = [command] if isinstance(command, str) else list(command)
			command    = [*prefix, identifier, 'python', '-u', '-c', self._CONTAINER_PARENT, path, *args]

			cwd = None
			env = dict(os.environ)
			env.pop('DOCKER_CONTEXT', None)
			env.setdefault('DOCKER_HOST', 'unix:///var/run/docker.sock')

		self._process = subprocess.Popen(
			command,
			cwd               = cwd,
			env               = env,
			stdin             = subprocess.PIPE,
			stdout            = subprocess.PIPE,
			stderr            = subprocess.PIPE,
			bufsize           = 0,
			start_new_session = os.name == 'posix'
		)

		if self._container is not None:
			command = ['docker', 'exec', '-i', identifier, 'python', '-u', '-c', self._CONTAINER_CONTROL, path]
			self._control = subprocess.Popen(command, env=env, stdin=subprocess.PIPE,
				stdout=subprocess.PIPE, bufsize=0, start_new_session=os.name == 'posix')

			if self._control.stdout.readline() != self._READY:
				raise RuntimeError('Container process did not establish its control connection')

			os.set_blocking(self._control.stdin.fileno(), False)

	# Close control input so a failed launch cannot leave an independent child alive.
	# ----------------------------------------------------------------------
	def _abort(self):
		if self._control is not None:
			self._control.stdin.close()
			self._control.stdout.close()
			self._control.wait()

		if self._process is not None:
			if self._container is None:
				self._process.kill()
			for pipe in (self._process.stdin, self._process.stdout, self._process.stderr):
				pipe.close()
			self._process.wait()

	# Resolve the actual child's exit status before releasing its registration.
	# ----------------------------------------------------------------------
	def _get_returncode(self):
		result = self._process.wait()
		if self._control is not None:
			with self._start_lock:
				self._control.stdin.close()
			try:
				result = int(self._control.stdout.readline())
				if self._control.wait() != 0:
					raise RuntimeError('Container process control failed')
			finally:
				self._control.stdout.close()
				self._control.wait()

		return result

	# Replace the state snapshot without exposing partially serialized JSON.
	# ----------------------------------------------------------------------
	def _write_state(self, status, returncode):
		self._directory.save('pending.json', {'status': status, 'returncode': returncode})
		os.replace(self._directory.join('pending.json'), self._state.get_path())

	# Drain each pipe independently so neither can block the other.
	# ----------------------------------------------------------------------
	def _capture(self, pipe, stream):
		try:
			with pipe:
				if stream.filter is None:
					texts = codecs.iterdecode(iter(partial(pipe.read, self._CHUNK_SIZE), b''), 'utf-8', errors='replace')
				else:
					texts = TextIOWrapper(pipe, encoding='utf-8', errors='replace', newline='\n')

				for text in texts:
					if text:
						stream.write(text)
		except Exception as error:
			self._errors.append(error)
			self.stop(signal.SIGKILL)

	# Publish completion only after both output streams have reached EOF.
	# ----------------------------------------------------------------------
	def _complete(self):
		try:
			self._returncode = self._get_returncode()
		except Exception as error:
			self._errors.append(error)
		finally:
			self._unregister()

		for reader in self._readers:
			reader.join()

		try:
			self._process.stdin.close()
		except OSError as error:
			self._errors.append(error)

		status = 'failed' if self._errors else 'exited'

		try:
			self._write_state(status, self._returncode)
		except Exception as error:
			self._errors.append(error)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Expose the child's native binary input pipe after launch.
	# ----------------------------------------------------------------------
	@property
	def stdin(self) -> BinaryIO:
		if self._process is not None:
			result = self._process.stdin
		else:
			raise RuntimeError('Process has not started')

		return result

	# Preserve output resource identity throughout the process lifetime.
	# ----------------------------------------------------------------------
	@property
	def stdout(self):
		if self._stdout is not None:
			result = self._stdout
		else:
			raise RuntimeError('Process has not started')

		return result

	# Keep diagnostic output independent of ordinary output.
	# ----------------------------------------------------------------------
	@property
	def stderr(self):
		if self._stderr is not None:
			result = self._stderr
		else:
			raise RuntimeError('Process has not started')

		return result

	# Expose the stable file containing the latest child lifecycle state.
	# ----------------------------------------------------------------------
	@property
	def state(self):
		if self._state is not None:
			result = self._state
		else:
			raise RuntimeError('Process has not started')

		return result

	# Start one child, without shell interpretation or restart policy.
	# ----------------------------------------------------------------------
	def start(self) -> None:
		with self._start_lock:
			if self._process is None:
				app = sys.modules['almasi.a'].__app__
				if app is None:
					raise RuntimeError('Process requires an active Almasi application')

				self._register()
				try:
					self._launch()
					self._directory = app.mkdir('processes', self._name, str(self._process.pid))
					self._stdout    = self._directory.touch('stdout.log')
					self._stderr    = self._directory.touch('stderr.log')
					self._state     = self._directory.touch('state.json')

					self._stdout.filter = self._filter_log
					self._stderr.filter = self._filter_log

					self._write_state('running', None)
				except BaseException:
					try:
						self._abort()
					finally:
						self._unregister()
					raise

				self._readers = (
					Thread(target=self._capture, args=(self._process.stdout, self._stdout)),
					Thread(target=self._capture, args=(self._process.stderr, self._stderr))
				)
				self._monitor = Thread(target=self._complete)

				for reader in self._readers:
					reader.start()

				self._monitor.start()
			else:
				raise RuntimeError('Process has already started')

	# Request the child's own shutdown without blocking the caller.
	# ----------------------------------------------------------------------
	def stop(self, sig: int = signal.SIGTERM) -> None:
		with self._start_lock:
			if self._process is not None:
				if self._control is None:
					self._process.send_signal(sig)
				elif not self._control.stdin.closed:
					try:
						self._control.stdin.write(bytes([sig]))
					except BrokenPipeError:
						pass

	# Wait for exit, drained output and publication of the final state.
	# ----------------------------------------------------------------------
	def wait(self, timeout: float | None = None) -> int:
		has_monitor = self._monitor is not None and self._monitor.ident is not None
		is_worker   = current_thread() in (*self._readers, self._monitor)

		if has_monitor and not is_worker:
			self._monitor.join(timeout)

			if not self._monitor.is_alive():
				if not self._errors:
					result = self._returncode
				else:
					raise RuntimeError('Process output or notification failed') from self._errors[0]
			else:
				raise subprocess.TimeoutExpired(self._command, timeout)
		else:
			raise RuntimeError('Wait requires a started process outside its callbacks')

		return result
