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

import codecs
import fcntl
import os
import re
import signal
import socket
import stat
import subprocess
from contextlib import suppress
from functools import partial
from io        import TextIOWrapper
from math      import isfinite
from operator  import attrgetter
from time     import time
from typing    import BinaryIO, Callable

from .lifecycle import Lifecycle
from .thread    import Thread


class Process(Lifecycle):

	_CHUNK_SIZE   = 65536  # Maximum pipe read size.
	_STOP_TIMEOUT = 30     # Default graceful termination deadline.
	_REGISTRY     = os.path.expanduser('~/.almasi/processes')  # Shared per-user socket namespace.
	_SOCKET_NAME  = re.compile(r'(.+)\.([1-9][0-9]*)\.sock', re.DOTALL)   # Named owner execution identity.
	_TIME_UNITS   = (1, 60, 3600, 86400)  # Units in the native ps elapsed-time column.

	_name              = None  # Logical process name.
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
	_completion_future = None  # Native retirement and drained output.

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
		stop_timeout : float                       = _STOP_TIMEOUT    # Graceful termination deadline.
	):
		is_name    = isinstance(name, str) and name not in ('', '.', '..') and os.path.basename(name) == name
		is_timeout = type(stop_timeout) in (int, float) and isfinite(stop_timeout) and stop_timeout >= 0
		is_signal  = isinstance(stop_signal, int) and not isinstance(stop_signal, bool)

		if is_name:
			if filter_log is None or callable(filter_log):
				if is_timeout and is_signal and stop_signal in signal.valid_signals():
					self._name         = name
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

	# Acquire one physical child and publish its stable resources.
	# ----------------------------------------------------------------------
	def __start__(self):
		if self._process is None:
			if self.__app__ is not None:
				self.__register__()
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
			self.__unregister__()

	# Reserve a unique name and publish the owner's native communication endpoint.
	# ----------------------------------------------------------------------
	def __register__(self):
		os.makedirs(self._REGISTRY, mode=0o700, exist_ok=True)
		directory = os.open(self._REGISTRY, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)

		try:
			info = os.fstat(directory)
			if info.st_uid == os.getuid() and not info.st_mode & 0o077:
				fcntl.flock(directory, fcntl.LOCK_EX)
				if self._name not in self.__cleanup__():
					self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
					try:
						self._socket.bind(os.path.join(self._REGISTRY, f'{self._name}.{os.getpid()}.sock'))
						self._socket.listen()
					except BaseException:
						self.__unregister__()
						raise
				else:
					raise RuntimeError(f'Process name already registered: {self._name}')
			else:
				raise PermissionError('Process registry must be private to its owner')
		finally:
			os.close(directory)

	# Withdraw only this execution's address and release its native endpoint.
	# ----------------------------------------------------------------------
	def __unregister__(self):
		if self._socket is not None:
			try:
				path = self._socket.getsockname()
				if path:
					with suppress(FileNotFoundError):
						os.unlink(path)
			finally:
				self._socket.close()
				self._socket = None

	# Remove dead owners without probing or filling live stream accept queues.
	# ----------------------------------------------------------------------
	@classmethod
	def __cleanup__(cls):
		names = set()

		with os.scandir(cls._REGISTRY) as entries:
			snapshot = time()
			output = subprocess.check_output(['ps', '-axo', 'pid=,etime=,stat='], text=True)
			owners = {}
			for line in output.splitlines():
				pid, elapsed, state = line.split()
				if not state.startswith('Z'):
					parts = reversed(elapsed.replace('-', ':').split(':'))
					seconds = sum(int(part) * unit for part, unit in zip(parts, cls._TIME_UNITS))
					owners[int(pid)] = snapshot - seconds - 1

			for entry in entries:
				match = cls._SOCKET_NAME.fullmatch(entry.name)
				if match is not None:
					with suppress(FileNotFoundError):
						info = entry.stat(follow_symlinks=False)
						if stat.S_ISSOCK(info.st_mode):
							name, pid = match.groups()
							started = owners.get(int(pid))
							created = getattr(info, 'st_birthtime', info.st_mtime)
							if started is None or started > created:
								os.unlink(entry.path)
							else:
								names.add(name)

		return names

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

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
		if self._process is not None:
			self._process.send_signal(sig)
