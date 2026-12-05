# ==============================================================================
# THREAD
# ==============================================================================
# PURPOSE:
# Give synchronous and asynchronous operations one execution destination.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: One OS thread, its event loop, operation admission and shutdown.
# Delegates: Coroutine execution and scheduling to asyncio; results to Future.
# ==============================================================================

import asyncio
from concurrent.futures import InvalidStateError
from contextlib         import suppress
from functools          import partial
from inspect            import isawaitable
from math               import isfinite
from threading          import Event, Lock, Thread as NativeThread, current_thread, local, main_thread
from typing             import Callable

from .future import Future, _execution_future, _finish_execution


class Thread:

	_main    = None     # Canonical destination for the process main thread.
	_current = local()  # Destination owned by each OS thread, without a shared registry.

	_publication = suppress(InvalidStateError)  # Reentrant native context for a result cancelled before publication.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Create a worker destination or bind the canonical main destination.
	# ----------------------------------------------------------------------
	def __init__(
		self,
		thread : NativeThread | None = None  # Existing main OS thread, for the canonical destination only.
	):
		if thread is None or (thread is main_thread() and self._main is None):
			self._initialize(thread)
		else:
			raise ValueError('Only the canonical Thread can bind to the main OS thread')

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Give created and adopted OS threads the same execution lifecycle.
	# ----------------------------------------------------------------------
	def _initialize(self, thread):
		self._loop     = None
		self._thread   = thread
		self._runner   = asyncio.Runner(loop_factory=asyncio.new_event_loop)
		self._lock     = Lock()
		self._finished = Event() if thread is not None else None
		self._tasks    = set()
		self._state    = 'new'

	# Run the event loop and finish every accepted operation before closing it.
	# ----------------------------------------------------------------------
	def _serve(self):
		self._current.thread = self

		try:
			with self._runner:
				try:
					self._loop.run_forever()
				finally:
					with self._lock:
						self._state = 'stopping'

					tasks = asyncio.all_tasks(self._loop) | self._tasks
					for task in tasks:
						self._cancel(task)

					if tasks:
						self._loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
		finally:
			if self._finished is not None:
				self._finished.set()

	# Deliver cancellation once on the operation's owning thread.
	# ----------------------------------------------------------------------
	def _cancel(self, task, future=None):
		if future is None or future.cancelled():
			if current_thread() is self._thread:
				if not isinstance(task, asyncio.Task) or not task.cancelling():
					task.cancel()
			else:
				with self._lock:
					if self._state != 'stopping':
						self._loop.call_soon_threadsafe(self._cancel, task)

	# Publish a direct result or the outcome of an awaitable.
	# ----------------------------------------------------------------------
	def _publish(self, future, value, error=None):
		try:
			if isinstance(value, asyncio.Future):
				self._tasks.discard(value)

				if value.cancelled():
					error = asyncio.CancelledError()
				else:
					error = value.exception()
					value = value.result() if error is None else None

			if isinstance(error, asyncio.CancelledError):
				future.cancel()
			else:
				with self._publication:
					if error is None:
						future.set_result(value)
					else:
						future.set_exception(error)
		finally:
			_finish_execution(future)

	# Invoke delayed work and await its result on the destination.
	# ----------------------------------------------------------------------
	async def _run(self, future, deadline, operation, args, kwargs):
		await asyncio.sleep(deadline - self._loop.time())

		if self._state != 'stopping' and not future.cancelled():
			value = operation(*args, **kwargs)
		else:
			raise asyncio.CancelledError

		return await value if isawaitable(value) else value

	# Execute synchronous work directly and track only actual awaitables.
	# ----------------------------------------------------------------------
	def _execute(self, future, operation, args, kwargs, deadline):
		if self._state != 'stopping' and not future.cancelled():
			try:
				value = operation(*args, **kwargs) if deadline is None else self._run(future, deadline, operation, args, kwargs)

				if isawaitable(value):
					task = asyncio.ensure_future(value)
					self._tasks.add(task)
					task.add_done_callback(partial(self._publish, future))
					future.add_done_callback(partial(self._cancel, task))
				else:
					self._publish(future, value)
			except BaseException as error:
				self._publish(future, None, error)
		else:
			self._publish(future, None, asyncio.CancelledError())

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Return the one execution destination bound to the process main thread.
	# ----------------------------------------------------------------------
	@classmethod
	def get_main(
		cls
	) -> 'Thread':
		return cls._main

	# Return the destination of this OS thread, adopting an external thread lazily.
	# ----------------------------------------------------------------------
	@classmethod
	def get_current(
		cls
	) -> 'Thread':
		if current_thread() is main_thread():
			thread = cls._main
		else:
			thread = getattr(cls._current, 'thread', None)
			if thread is None:
				thread = object.__new__(cls)
				thread._initialize(current_thread())
				cls._current.thread = thread

		return thread

	# Launch a worker loop or run an adopted loop on its existing OS thread.
	# ----------------------------------------------------------------------
	def start(
		self
	) -> None:
		with self._lock:
			if self._state == 'new':
				if self._thread is None or current_thread() is self._thread:
					self._loop  = self._loop or self._runner.get_loop()
					self._state = 'started'

					if self._thread is None:
						self._thread = NativeThread(target=self._serve)
						self._thread.start()
				else:
					raise RuntimeError('An adopted Thread must start on its own OS thread')
			else:
				raise RuntimeError('Thread has already started')

		if current_thread() is self._thread:
			self._serve()

	# Schedule a callable and return its result without blocking the caller.
	# ----------------------------------------------------------------------
	def run(
		self,
		operation : Callable,   # Callable producing a value or an awaitable.
		*args,                  # Positional arguments of the operation.
		delay     : float = 0,  # Minimum delay before invocation.
		**kwargs                # Keyword arguments of the operation.
	) -> Future:
		if callable(operation):
			if isfinite(delay) and delay >= 0:
				with self._lock:
					if self._state != 'stopping':
						if self._loop is None:
							self._loop = self._runner.get_loop()

						future   = _execution_future(self._lock)
						deadline = self._loop.time() + delay if delay else None
						schedule = self._loop.call_soon if current_thread() is self._thread else self._loop.call_soon_threadsafe
						schedule(self._execute, future, operation, args, kwargs, deadline)
					else:
						raise RuntimeError('Thread is stopping or stopped')
			else:
				raise ValueError('Thread delay must be finite and nonnegative')
		else:
			raise TypeError('Thread operation must be callable')

		return future

	# Stop accepting work, cancel awaitables and wait for external cleanup.
	# ----------------------------------------------------------------------
	def stop(
		self
	) -> None:
		with self._lock:
			if self._state in ('started', 'stopping'):
				if self._state == 'started':
					self._state = 'stopping'
					self._loop.call_soon_threadsafe(self._loop.stop)
			else:
				raise RuntimeError('Thread has not started')

		if current_thread() is not self._thread:
			if self._finished is not None:
				self._finished.wait()
			else:
				self._thread.join()


# Establish the main destination once without allocating an event loop.
# ------------------------------------------------------------------------------
Thread._main = Thread(main_thread())
