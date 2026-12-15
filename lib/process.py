# ==============================================================================
# PROCESS
# ==============================================================================
# PURPOSE:
# Own a child process and expose its output and lifecycle as live resources.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Launch, pipe draining, termination and completion.
# Delegates: OS execution to subprocess; history and notifications to resources.
# ==============================================================================

import codecs
import os
import signal
import subprocess
import sys
from functools import partial
from io        import TextIOWrapper
from threading import Lock, Thread, current_thread, enumerate as enumerate_threads
from typing    import BinaryIO, Callable

from .thread import Thread as AlmasiThread


class Process:

	_CHUNK_SIZE = 65536

	_current      = None
	_current_lock = Lock()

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
		filter_log : Callable[[str], str] | None = None   # Transform each captured line before logging.
	):
		if not (isinstance(name, str) and name not in ('', '.', '..') and os.path.basename(name) == name):
			raise ValueError('Process name must be a single directory name')

		if filter_log is not None and not callable(filter_log):
			raise TypeError('filter_log must be callable or None')

		self._initialize(name, command, cwd, env, filter_log)

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Initialize the handle without assuming that it owns a child process.
	# ----------------------------------------------------------------------
	def _initialize(self, name, command, cwd, env, filter_log):
		self._name       = name
		self._filter_log = filter_log
		self._pid        = None
		self._command    = command
		self._cwd        = cwd
		self._env        = env

		self._directory = None
		self._stdout    = None
		self._stderr    = None
		self._state     = None

		self._process    = None
		self._monitor    = None
		self._readers    = ()
		self._errors     = []
		self._start_lock = Lock()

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
			self._process.kill()

	# Publish completion only after both output streams have reached EOF.
	# ----------------------------------------------------------------------
	def _complete(self):
		returncode = self._process.wait()

		for reader in self._readers:
			reader.join()

		try:
			self._process.stdin.close()
		except OSError as error:
			self._errors.append(error)

		status = 'failed' if self._errors else 'exited'

		try:
			self._write_state(status, returncode)
		except Exception as error:
			self._errors.append(error)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Return the canonical handle of this process without launching a child.
	# ----------------------------------------------------------------------
	@classmethod
	def get_current(cls) -> 'Process':
		with cls._current_lock:
			pid = os.getpid()
			if cls._current is None or cls._current._pid != pid:
				process = object.__new__(cls)
				process._initialize(None, None, None, None, None)
				process._pid = pid
				cls._current = process

			result = cls._current

		return result

	# Derive a fresh mapping of live Almasi threads from native thread bindings.
	# ----------------------------------------------------------------------
	@property
	def threads(self) -> dict[int, AlmasiThread]:
		if self is not self.get_current():
			raise NotImplementedError('Thread discovery is available only in the current process')

		result = {}
		for thread in enumerate_threads():
			reference = getattr(thread, 'almasi_thread', None)
			if reference is not None:
				binding = reference()
				if binding is not None:
					identifier, destination = binding()
					result[identifier] = destination

		return result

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
			if self._pid is not None:
				raise RuntimeError('Cannot launch the current process')

			if self._process is None:
				app = sys.modules['almasi.a'].__app__
				if app is None:
					raise RuntimeError('Process requires an active Almasi application')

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

				try:
					self._directory = app.mkdir('processes', self._name, str(self._process.pid))
					self._stdout    = self._directory.touch('stdout.log')
					self._stderr    = self._directory.touch('stderr.log')
					self._state     = self._directory.touch('state.json')

					self._stdout.filter = self._filter_log
					self._stderr.filter = self._filter_log
				except BaseException:
					self._process.kill()
					self._process.wait()
					for pipe in (self._process.stdin, self._process.stdout, self._process.stderr):
						pipe.close()
					raise

				self._readers = (
					Thread(target=self._capture, args=(self._process.stdout, self._stdout)),
					Thread(target=self._capture, args=(self._process.stderr, self._stderr))
				)
				self._monitor = Thread(target=self._complete)
			else:
				raise RuntimeError('Process has already started')

		try:
			self._write_state('running', None)
		finally:
			for reader in self._readers:
				reader.start()

			self._monitor.start()

	# Request the child's own shutdown without blocking the caller.
	# ----------------------------------------------------------------------
	def stop(self, sig: int = signal.SIGTERM) -> None:
		if self._pid is not None:
			raise RuntimeError('Cannot stop the current process through a child handle')

		if self._process is not None:
			self._process.send_signal(sig)

	# Wait for exit, drained output and publication of the final state.
	# ----------------------------------------------------------------------
	def wait(self, timeout: float | None = None) -> int:
		has_monitor = self._monitor is not None and self._monitor.ident is not None
		is_worker   = current_thread() in (*self._readers, self._monitor)

		if has_monitor and not is_worker:
			self._monitor.join(timeout)

			if not self._monitor.is_alive():
				if not self._errors:
					result = self._process.returncode
				else:
					raise RuntimeError('Process output or notification failed') from self._errors[0]
			else:
				raise subprocess.TimeoutExpired(self._command, timeout)
		else:
			raise RuntimeError('Wait requires a started process outside its callbacks')

		return result
