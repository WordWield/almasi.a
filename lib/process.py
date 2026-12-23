# ==============================================================================
# PROCESS
# ==============================================================================
# PURPOSE:
# Own a child process and expose its output and lifecycle as live resources.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Native execution, pipe capture, termination policy and history.
# Delegates: Lifetime to Lifecycle, execution waiting to Thread and Future.
# ==============================================================================

import asyncio
import codecs
import fcntl
import json
import os
import pickle
import re
import select
import signal
import socket
import stat
import subprocess
import sys
from contextlib import contextmanager, suppress
from functools import partial
from io        import TextIOWrapper
from math      import isfinite
from operator  import attrgetter
from threading import Lock as NativeLock
from time     import time
from typing    import BinaryIO, Callable

from .directory import Directory
from .future    import Future
from .lifecycle import Lifecycle
from .thread    import Thread


class Process(Lifecycle):

	_CHUNK_SIZE   = 65536  # Maximum pipe read size.
	_STOP_TIMEOUT = 30     # Default graceful termination deadline.
	_REGISTRY     = os.path.expanduser('~/.almasi/processes')  # Shared per-user socket namespace.
	_SOCKET_NAME  = re.compile(r'(.+)\.([1-9][0-9]*)\.sock', re.DOTALL)   # Named native child identity.
	_TIME_UNITS   = (1, 60, 3600, 86400)  # Units in the native ps elapsed-time column.
	_IO_TIMEOUT   = 5                    # Bound incomplete local protocol messages.
	_POLL_TIMEOUT = 0.1                  # Observe endpoint retirement while idle.
	_MESSAGE_SIZE  = 65536  # Maximum control message in bytes.
	_START_TIMEOUT = 30     # Maximum startup handoff time.
	_DAEMON_ENTRY  = 'from almasi import a; a.Process._run_daemon()'  # Invoke the existing owner.

	_name              = None  # Logical process name.
	_daemon            = False # Whether execution survives the initiating interpreter.
	_owner_process     = None  # Independent interpreter owning a detached execution.
	_launch_future     = None  # Startup handoff in progress.
	_command           = None  # Executable and arguments.
	_cwd               = None  # Child working directory.
	_env               = None  # Child environment.
	_filter_log        = None  # Transform captured output.
	_stop_signal       = None  # Initial termination signal.
	_stop_timeout      = None  # Graceful termination deadline.
	_directory         = None  # Retained process history.
	_stdout            = None  # Captured standard output.
	_stderr            = None  # Captured diagnostic output.
	_state             = None  # Published native state.
	_process           = None  # Acquired native child.
	_socket            = None  # Owned registration endpoint.
	_socket_identity   = None  # Identity of the published filesystem entry.
	_completion_future = None  # Native retirement and drained output.
	_listener_future   = None  # Control endpoint admission until withdrawal.
	_remote            = False # Whether this instance addresses an existing execution.
	_remote_socket     = None  # Connected identity of the exact remote execution.
	_remote_reader     = None  # Framed control replies from the connected owner.
	_remote_lock       = None  # Serialize operations on the connected identity.
	_remote_outcome    = None  # Terminal outcome reported by the original owner.

	stdout = property(attrgetter('_stdout'))  # Stable captured standard output.
	stderr = property(attrgetter('_stderr'))  # Stable captured diagnostic output.
	state  = property(attrgetter('_state'))   # Stable native state snapshot.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Keep the launch configuration until an OS process has an identity.
	# ----------------------------------------------------------------------
	def __init__(
		self,
		name         : str,                                           # Logical process name.
		command      : str | list[str] | tuple[str, ...],             # Executable and arguments.
		cwd          : str | None                  = None,            # Child working directory.
		env          : dict[str, str] | None       = None,            # Child environment.
		filter_log   : Callable[[str], str] | None = None,            # Transform captured lines.
		stop_signal  : int                         = signal.SIGTERM,  # Initial termination signal.
		stop_timeout : float                       = _STOP_TIMEOUT,   # Graceful termination deadline.
		daemon       : bool                        = False            # Preserve execution after caller exit.
	):
		is_name    = isinstance(name, str) and name not in ('', '.', '..') and os.path.basename(name) == name
		is_timeout = type(stop_timeout) in (int, float) and isfinite(stop_timeout) and stop_timeout >= 0
		is_signal  = isinstance(stop_signal, int) and not isinstance(stop_signal, bool)

		if is_name:
			if filter_log is None or callable(filter_log):
				if is_timeout and is_signal and stop_signal in signal.valid_signals() and type(daemon) is bool:
					self._name         = name
					self._daemon       = daemon
					self._command      = command
					self._cwd          = cwd
					self._env          = env
					self._filter_log   = filter_log
					self._stop_signal  = stop_signal
					self._stop_timeout = stop_timeout
				else:
					raise ValueError('Invalid process termination policy')
			else:
				raise TypeError('filter_log must be callable or None')
		else:
			raise ValueError('Process name must be a single directory name')

	# Acquire a connected identity without starting another native process.
	# ----------------------------------------------------------------------
	@classmethod
	def __class_getitem__(
		cls,
		key : str | int  # Registered name or native PID.
	) -> 'Process | None':
		result = None

		if type(key) in (str, int):
			if os.path.isdir(cls._REGISTRY):
				with cls._lock_registry():
					for name, pid in cls.__cleanup__().items():
						if key in (name, pid):
							path   = os.path.join(cls._REGISTRY, f'{name}.{pid}.sock')
							result = cls._connect(path)
							break
		else:
			raise TypeError('Process key must be a name or PID')

		return result

	# Acquire one physical child and publish its stable resources.
	# ----------------------------------------------------------------------
	def __start__(self):
		if self._process is None:
			if self.__app__ is not None:
				with self._lock_registry():
					if self._name not in self.__cleanup__():
						self._process = subprocess.Popen(
							self._command,
							cwd               = self._cwd,
							env               = self._env,
							stdin             = subprocess.PIPE,
							stdout            = subprocess.PIPE,
							stderr            = subprocess.PIPE,
							bufsize           = 0,
							start_new_session = os.name == 'posix'
						)
						self._directory = self.__app__.mkdir('processes', self._name, str(self._process.pid))
						self._stdout    = self._directory.touch('stdout.log')
						self._stderr    = self._directory.touch('stderr.log')
						self._state     = self._directory.touch('state.json')

						self._stdout.filter = self._stderr.filter = self._filter_log
						self._write_state('running', None)
						self.__register__()
					else:
						raise RuntimeError(f'Process name already registered: {self._name}')

				self._completion_future = Thread().start(self._complete)
			else:
				raise RuntimeError('Process requires an active Almasi application')
		else:
			raise RuntimeError('Process has already started')

	# Serve until native termination and output retirement are confirmed.
	# ----------------------------------------------------------------------
	def __serve__(self):
		return self._completion_future

	# Apply one termination policy and await the acquired child's release.
	# ----------------------------------------------------------------------
	async def __stop__(self):
		try:
			if self._completion_future is not None:
				try:
					if self._process.poll() is None:
						try:
							self.send_signal(self._stop_signal)
						finally:
							_, pending_futures = await Thread.__await_first__(
								self._completion_future, timeout=self._stop_timeout
							)
							if pending_futures:
								self.send_signal(signal.SIGKILL)
				finally:
					await self._completion_future
			elif self._process is not None:
				with self._process:
					self._process.kill()
					await Thread().start(self._process.wait)

				if self._state is not None:
					self._write_state('failed', self._process.returncode)
		finally:
			try:
				self.__unregister__()
			finally:
				if self._listener_future is not None:
					await self._listener_future

	# Publish the acquired child's PID as its only discovery address.
	# ----------------------------------------------------------------------
	def __register__(self):
		self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
		path         = os.path.join(self._REGISTRY, f'{self._name}.{self._process.pid}.sock')

		self._socket.bind(path)
		info                  = os.lstat(path)
		self._socket_identity = info.st_dev, info.st_ino
		self._socket.listen()
		self._socket.settimeout(self._POLL_TIMEOUT)
		self._listener_future = Thread().start(partial(self._listen, self._socket))

	# Withdraw only this execution's address and release its native endpoint.
	# ----------------------------------------------------------------------
	def __unregister__(self):
		if self._socket is not None:
			try:
				if self._socket_identity is not None:
					with self._lock_registry(), suppress(FileNotFoundError):
						path = self._socket.getsockname()
						info = os.lstat(path)

						if (info.st_dev, info.st_ino) == self._socket_identity:
							os.unlink(path)
			finally:
				self._socket.close()
				self._socket          = None
				self._socket_identity = None

	# Remove dead native executions without filling live stream accept queues.
	# ----------------------------------------------------------------------
	@classmethod
	def __cleanup__(cls):
		names = {}

		with os.scandir(cls._REGISTRY) as entries:
			snapshot = time()
			output = subprocess.check_output(['ps', '-axo', 'pid=,etime=,stat='], text=True)
			processes = {}
			for line in output.splitlines():
				pid, elapsed, state = line.split()
				if not state.startswith('Z'):
					parts = reversed(elapsed.replace('-', ':').split(':'))
					seconds = sum(int(part) * unit for part, unit in zip(parts, cls._TIME_UNITS))
					processes[int(pid)] = snapshot - seconds - 1

			for entry in entries:
				match = cls._SOCKET_NAME.fullmatch(entry.name)
				if match is not None:
					with suppress(FileNotFoundError):
						info = entry.stat(follow_symlinks=False)
						if stat.S_ISSOCK(info.st_mode):
							name, pid = match.groups()
							started = processes.get(int(pid))
							created = getattr(info, 'st_birthtime', info.st_mtime)
							if started is None or started > created:
								os.unlink(entry.path)
							else:
								names[name] = int(pid)

		return names

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Serialize name admission, publication and withdrawal across interpreters.
	# ----------------------------------------------------------------------
	@classmethod
	@contextmanager
	def _lock_registry(cls):
		os.makedirs(cls._REGISTRY, mode=0o700, exist_ok=True)
		directory = os.open(cls._REGISTRY, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)

		try:
			info = os.fstat(directory)

			if info.st_uid == os.getuid() and not info.st_mode & 0o077:
				fcntl.flock(directory, fcntl.LOCK_EX)
				yield
			else:
				raise PermissionError('Process registry must be private to its owner')
		finally:
			os.close(directory)

	# Retain the actual execution and its history, independent of its caller.
	# ----------------------------------------------------------------------
	def _bind_connection(self, connection, reader, description):
		directory = Directory(sys.modules['almasi.a'], description['directory'], description['name'])

		self._name          = description['name']
		self._directory     = directory
		self._stdout        = directory['stdout.log']
		self._stderr        = directory['stderr.log']
		self._state         = directory['state.json']
		self._remote_socket = connection
		self._remote_reader = reader
		self._remote_lock   = NativeLock()
		self._remote        = True

	# Connect to an existing execution and retain its native history carriers.
	# ----------------------------------------------------------------------
	@classmethod
	def _connect(cls, path):
		result     = None
		connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
		reader     = None

		try:
			connection.settimeout(cls._IO_TIMEOUT)
			connection.connect(path)
			reader      = connection.makefile('rb')
			description = cls._receive(reader)

			if description is not None:
				connection.settimeout(None)
				candidate = cls.__new__(cls)
				candidate._bind_connection(connection, reader, description)
				result = candidate
		except (FileNotFoundError, ConnectionRefusedError, ConnectionResetError, TimeoutError):
			result = None
		finally:
			if result is None:
				if reader is not None:
					reader.close()

				connection.close()

		return result

	# Hand ownership to a fresh interpreter through a private inherited socket.
	# ----------------------------------------------------------------------
	def _launch_daemon(self):
		if self.__app__ is not None:
			configuration = pickle.dumps({
				'root'     : self.__app__.join(),
				'registry' : self._REGISTRY,
				'options'  : {
					'name'         : self._name,
					'command'      : self._command,
					'cwd'          : self._cwd,
					'env'          : self._env,
					'filter_log'   : self._filter_log,
					'stop_signal'  : self._stop_signal,
					'stop_timeout' : self._stop_timeout
				}
			})
			connection, child = socket.socketpair()
			reader = None

			try:
				with child:
					self._owner_process = subprocess.Popen(
						[sys.executable, '-c', self._DAEMON_ENTRY, str(child.fileno())],
						pass_fds          = (child.fileno(),),
						stdin             = subprocess.DEVNULL,
						stdout            = subprocess.DEVNULL,
						stderr            = subprocess.DEVNULL,
						start_new_session = True
					)

				connection.settimeout(self._START_TIMEOUT)
				connection.sendall(configuration)
				reader      = connection.makefile('rb')
				description = self._receive(reader)

				if description is not None and 'error' not in description:
					connection.settimeout(None)
					self._bind_connection(connection, reader, description)
					self._send(connection, ['ready'])
				else:
					reason = description['error'] if description is not None else 'Owner exited before readiness'
					raise RuntimeError(reason)
			except BaseException:
				if reader is not None:
					reader.close()

				connection.close()
				self._remote = False

				if self._owner_process is not None:
					self._owner_process.wait()

				raise
		else:
			raise RuntimeError('Process requires an active Almasi application')

	# Enter the same Process lifecycle with configuration from our own launcher.
	# ----------------------------------------------------------------------
	@classmethod
	def _run_daemon(cls):
		with socket.socket(fileno=int(sys.argv[1])) as connection, connection.makefile('rb') as reader:
			connection.settimeout(cls._START_TIMEOUT)
			configuration = pickle.load(reader)
			lib           = sys.modules['almasi.a']
			lib.A.__app__ = Directory(lib, configuration['root'], 'process_owner')
			cls._REGISTRY = configuration['registry']
			process       = cls(**configuration['options'])

			asyncio.run(process._own_daemon(connection, reader))

	# Transfer readiness once, then let the ordinary Lifecycle own retirement.
	# ----------------------------------------------------------------------
	async def _own_daemon(self, connection, reader):
		try:
			lifetime_future = await self.start()
		except Exception as error:
			with suppress(OSError):
				self._send(connection, {'error': str(error)})

			raise

		try:
			self._send(connection, self._describe())

			if await Thread.run_in_thread(self._receive, reader) != ['ready']:
				raise ConnectionError('Process startup handoff was abandoned')
		except BaseException:
			await self.stop()
			raise

		session_future = Thread().start(partial(self._serve_connection, connection, reader))

		await Thread.__await_all__(lifetime_future, session_future)

		if lifetime_future.status == Future.FAILED:
			await lifetime_future

	# Observe detached ownership without keeping the initiating interpreter alive.
	# ----------------------------------------------------------------------
	async def _observe_daemon(self, ready_future):
		ready_future.set_result(None)

		try:
			while self._owner_process.poll() is None:
				await asyncio.sleep(self._POLL_TIMEOUT)
		except asyncio.CancelledError:
			try:
				outcome = await Thread.run_in_thread(self._exchange, ['stop'])
			finally:
				await Thread.run_in_thread(self._owner_process.wait)
		else:
			outcome = self._exchange(['status'])

		self._check_outcome(outcome)

	# Describe the acquired resources without reproducing their state.
	# ----------------------------------------------------------------------
	def _describe(self):
		return {'name': self._name, 'directory': self._directory.get_path()}

	# Admit independent connected operations until the listening endpoint is withdrawn.
	# ----------------------------------------------------------------------
	def _listen(self, listener):
		try:
			while listener.fileno() >= 0:
				with suppress(TimeoutError):
					connection, _ = listener.accept()
					Thread().start(partial(self._serve_connection, connection))
		except OSError:
			if listener.fileno() >= 0:
				raise

	# Send one bounded JSON message on the connected execution identity.
	# ----------------------------------------------------------------------
	@staticmethod
	def _send(connection, message):
		connection.sendall(json.dumps(message).encode('utf-8') + b'\n')

	# Decode one control frame without loading executable Python objects.
	# ----------------------------------------------------------------------
	@classmethod
	def _receive(cls, reader):
		line = reader.readline(cls._MESSAGE_SIZE + 1)

		if len(line) <= cls._MESSAGE_SIZE:
			result = json.loads(line) if line else None
		else:
			raise ValueError('Process control message is too large')

		return result

	# Report actual retirement to an admitted observer even after socket withdrawal.
	# ----------------------------------------------------------------------
	async def _serve_connection(self, connection, reader=None):
		acquired = reader is not None

		with connection, (reader if acquired else connection.makefile('rb')) as reader:
			connection.settimeout(self._IO_TIMEOUT)

			try:
				if acquired or (self._running and self._process.poll() is None):
					if not acquired:
						self._send(connection, self._describe())
					connected = True

					while connected and not self._lifetime_future.is_done():
						ready, _, _ = select.select((connection,), (), (), self._POLL_TIMEOUT)

						if ready:
							request   = self._receive(reader)
							connected = request is not None

							if connected:
								if request == ['stop']:
									await self._lifetime_future.acancel()
								elif isinstance(request, list) and len(request) == 2 and request[0] == 'signal':
									self.send_signal(request[1])
									self._send(connection, {'status': None})
								else:
									raise ValueError('Unknown Process control operation')

					if connected:
						self._send(connection, {'status': self._lifetime_future.status})
				else:
					self._send(connection, None)
			except (OSError, ValueError, TypeError):
				# Invalid or abandoned requests cannot terminate their target.
				with suppress(OSError):
					connection.shutdown(socket.SHUT_RDWR)

	# Use the retained connection rather than resolving a possibly reused name or PID.
	# ----------------------------------------------------------------------
	def _exchange(self, request):
		with self._remote_lock:
			if self._remote_outcome is None:
				ready, _, _ = select.select((self._remote_socket,), (), (), 0)
				if not ready:
					with suppress(BrokenPipeError, ConnectionResetError):
						self._send(self._remote_socket, request)

				reply = self._receive(self._remote_reader)

				if reply is not None:
					if reply['status'] is not None:
						self._remote_outcome = reply['status']
						self._remote_reader.close()
						self._remote_socket.close()

					result = reply['status']
				else:
					raise ConnectionError('Process owner disconnected before reporting retirement')
			else:
				result = self._remote_outcome

		return result

	# Reflect the original owner's terminal outcome on the local execution handle.
	# ----------------------------------------------------------------------
	def _stop_remote(self):
		self._check_outcome(self._exchange(['stop']))

	# Preserve the terminal meaning of the owner's original Lifetime Future.
	# ----------------------------------------------------------------------
	@staticmethod
	def _check_outcome(outcome):
		if outcome == Future.SUCCEEDED:
			result = None
		elif outcome == Future.CANCELLED:
			raise asyncio.CancelledError()
		else:
			raise RuntimeError('Remote Process failed during retirement')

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
			self._process.kill()
			raise RuntimeError('Process output or notification failed') from error

	# Retire the native child and all output on its dedicated worker.
	# ----------------------------------------------------------------------
	async def _complete(self):
		reader_futures = []
		try:
			with self._process:
				try:
					for pipe, stream in ((self._process.stdout, self._stdout), (self._process.stderr, self._stderr)):
						reader_futures.append(Thread().start(partial(self._capture, pipe, stream)))

					self._process.wait()
				finally:
					if self._process.poll() is None:
						self._process.kill()
						self._process.wait()

					await Thread.__await_all__(*reader_futures)
					for reader_future in reader_futures:
						await reader_future
		except Exception:
			self._write_state('failed', self._process.returncode)
			raise
		else:
			self._write_state('exited', self._process.returncode)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Launch only a newly constructed Process, never a discovered execution.
	# ----------------------------------------------------------------------
	async def start(
		self,
		*args,    # Inherited Lifecycle acquisition arguments.
		**kwargs  # Inherited Lifecycle acquisition options.
	) -> Future:
		if not self._remote and self._launch_future is None:
			if self._daemon:
				if not args and not kwargs:
					self._launch_future = Thread().start(self._launch_daemon)

					try:
						await self._launch_future
						ready_future = Future()
						result = self._lifetime_future = Thread(daemon=True).start(
							partial(self._observe_daemon, ready_future)
						)
						await ready_future
					except BaseException:
						await Thread.__await_all__(self._launch_future)

						if self._remote:
							if self._lifetime_future is not None:
								await self._lifetime_future.acancel()
							else:
								await Thread.__await_all__(Thread().start(self._stop_remote))
								await Thread.run_in_thread(self._owner_process.wait)
						else:
							self._launch_future = None

						raise
				else:
					raise TypeError('Process start accepts no arguments')
			else:
				result = await super().start(*args, **kwargs)
		else:
			raise RuntimeError('Process has already started')

		return result

	# Stop the exact execution and retain the same terminal handle on repeated calls.
	# ----------------------------------------------------------------------
	async def stop(self) -> Future | None:
		if self._remote:
			if self._lifetime_future is None:
				self._lifetime_future = Thread().start(self._stop_remote)

			result = self._lifetime_future
			if not result.is_done():
				if self._daemon:
					await result.acancel()
				else:
					await Thread.__await_all__(result)

				if result.status == Future.FAILED:
					await result
		else:
			result = await super().stop()

		return result

	# Expose the child's native binary input pipe after launch.
	# ----------------------------------------------------------------------
	@property
	def stdin(self) -> BinaryIO | None:
		return self._process.stdin if self._process is not None else None

	# Send an explicit native signal without assuming termination.
	# ----------------------------------------------------------------------
	def send_signal(
		self,
		sig : int  # Signal delivered to the acquired native process.
	) -> None:
		if self._remote:
			self._exchange(['signal', sig])
		elif self._process is not None:
			self._process.send_signal(sig)
