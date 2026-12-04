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
from functools          import partial
from inspect            import isawaitable
from math               import isfinite
from threading          import Event, Lock, Thread as NativeThread, current_thread, main_thread
from typing             import Callable

from .future import Future


class Thread:

	_main = None  # Canonical destination for the process main thread.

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
			self._loop      = None
			self._thread    = thread
			self._runner    = asyncio.Runner(loop_factory=asyncio.new_event_loop)
			self._lock      = Lock()
			self._finished  = Event() if thread is main_thread() else None
			self._tasks     = set()
			self._state     = 'new'
		else:
			raise ValueError('Only the canonical Thread can bind to the main OS thread')

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Run the event loop and finish every accepted operation before closing it.
	# ----------------------------------------------------------------------
	def _serve(self):
		asyncio.set_event_loop(self._loop)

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
			asyncio.set_event_loop(None)

			if self._finished is not None:
				self._finished.set()

	# Cancel pending work or forward result cancellation to its task.
	# ----------------------------------------------------------------------
	def _cancel(self, task):
		if not isinstance(task, asyncio.Task) or not task.cancelling():
			task.cancel()

	# Forward cancellation from a result to its task on the owning loop.
	# ----------------------------------------------------------------------
	def _cancel_result(self, task, future):
		if future.cancelled():
			with self._lock:
				if self._state != 'stopping':
					self._loop.call_soon_threadsafe(self._cancel, task)

	# Publish a direct result or the outcome of an awaitable.
	# ----------------------------------------------------------------------
	def _publish(self, future, value, error=None):
		if isinstance(value, asyncio.Future):
			self._tasks.discard(value)

			if value.cancelled():
				future.cancel()
				return

			error = value.exception()
			value = value.result() if error is None else None

		try:
			if error is None:
				future.set_result(value)
			else:
				future.set_exception(error)
		except InvalidStateError:
			if not future.cancelled():
				raise

	# Invoke delayed work and await its result on the destination.
	# ----------------------------------------------------------------------
	async def _run(self, future, deadline, operation, args, kwargs):
		await asyncio.sleep(deadline - self._loop.time())

		if self._state == 'stopping' or future.cancelled():
			raise asyncio.CancelledError

		value = operation(*args, **kwargs)
		return await value if isawaitable(value) else value

	# Execute synchronous work directly and track only actual awaitables.
	# ----------------------------------------------------------------------
	def _execute(self, future, operation, args, kwargs, deadline):
		if self._state == 'stopping' or future.cancelled():
			future.cancel()
			return

		try:
			value = operation(*args, **kwargs) if deadline is None else self._run(future, deadline, operation, args, kwargs)

			if isawaitable(value):
				task = asyncio.ensure_future(value)
				self._tasks.add(task)
				task.add_done_callback(partial(self._publish, future))
				future.add_done_callback(partial(self._cancel_result, task))
			else:
				self._publish(future, value)
		except asyncio.CancelledError:
			future.cancel()
		except BaseException as error:
			self._publish(future, None, error)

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

	# Start the worker loop or run the main loop on the main OS thread.
	# ----------------------------------------------------------------------
	def start(
		self
	) -> None:
		with self._lock:
			if self._state != 'new':
				raise RuntimeError('Thread has already started')
			if self._thread is not None and current_thread() is not self._thread:
				raise RuntimeError('The main Thread must start on the main OS thread')

			self._loop  = self._loop or self._runner.get_loop()
			self._state = 'started'

			if self._thread is None:
				self._thread = NativeThread(target=self._serve)
				self._thread.start()

		if self._thread is main_thread():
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
		if not callable(operation):
			raise TypeError('Thread operation must be callable')
		if not isfinite(delay) or delay < 0:
			raise ValueError('Thread delay must be finite and nonnegative')

		future = Future()

		with self._lock:
			if self._state == 'stopping':
				raise RuntimeError('Thread is stopping or stopped')
			if self._loop is None:
				self._loop = self._runner.get_loop()

			deadline = self._loop.time() + delay if delay else None
			schedule = self._loop.call_soon if current_thread() is self._thread else self._loop.call_soon_threadsafe
			schedule(self._execute, future, operation, args, kwargs, deadline)

		return future

	# Stop accepting work, cancel awaitables and wait for external cleanup.
	# ----------------------------------------------------------------------
	def stop(
		self
	) -> None:
		with self._lock:
			if self._state == 'started':
				self._state = 'stopping'
				self._loop.call_soon_threadsafe(self._loop.stop)
			elif self._state != 'stopping':
				raise RuntimeError('Thread has not started')

		if current_thread() is not self._thread:
			if self._thread is main_thread():
				self._finished.wait()
			else:
				self._thread.join()


# Establish the main destination once without allocating an event loop.
# ------------------------------------------------------------------------------
Thread._main = Thread(main_thread())
