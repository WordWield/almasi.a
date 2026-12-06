# ==============================================================================
# THREAD
# ==============================================================================
# PURPOSE:
# Give synchronous and asynchronous operations one execution destination.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: OS thread, event loop, operation admission, termination and shutdown.
# Delegates: Native scheduling to asyncio and terminal outcomes to Future.
# ==============================================================================

import asyncio

from functools import partial
from inspect   import isawaitable, iscoroutine, getcoroutinestate, CORO_CREATED
from math      import isfinite
from threading import Lock, Thread as NativeThread, current_thread, local, main_thread
from typing    import Callable

from .future import Future


class Thread:

	_main    = None     # Canonical destination for the process main thread.
	_current = local()  # Canonical destination associated with each OS thread.

	_owns_thread = None   # Whether shutdown must join a worker created here.
	_daemon      = False  # Whether a created worker permits process exit.
	_loop        = None   # Owned event loop, allocated on demand.
	_thread      = None   # Existing or created native OS thread.
	_runner      = None   # Owns event loop creation and closure.
	_lock        = None   # Serializes admission, withdrawal and execution claims.
	_finished    = None   # Independent shutdown outcome for external observers.
	_operations  = None   # Future to queued (loop, handle), executing None or native awaitable.
	_state       = None   # Destination lifecycle, independent of operation outcomes.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Create an independent worker destination without launching it.
	# ----------------------------------------------------------------------
	def __init__(
		self,
		daemon: bool = False  # Allow process exit without waiting for this worker.
	):
		if isinstance(daemon, bool):
			self._initialize(None)
			self._daemon = daemon
		else:
			raise TypeError('Thread daemon must be bool')

	# Withdraw queued work or request native cancellation under the shared lock.
	# ----------------------------------------------------------------------
	def __request_cancel__(self, future):
		item = self._operations[future]

		if isinstance(item, tuple):
			loop, handle = item
			if not loop.is_running() or current_thread() is self._thread:
				handle.cancel()
			else:
				loop.call_soon_threadsafe(handle.cancel)

			self._finish(future, error=asyncio.CancelledError())
		elif isinstance(item, asyncio.Future):
			loop     = item.get_loop()
			schedule = loop.call_soon if current_thread() is self._thread else loop.call_soon_threadsafe
			schedule(self._cancel_native, item)

	# Detect direct self-wait on the executing callable or task.
	# ----------------------------------------------------------------------
	def __is_current_execution__(self, future):
		result = False
		if current_thread() is self._thread:
			with self._lock:
				if future in self._operations:
					item = self._operations[future]
					if item is None:
						result = True
					elif isinstance(item, asyncio.Task):
						result = asyncio.current_task(loop=item.get_loop()) is item

		return result

	# Return the current execution's handle, admitting an external Task on demand.
	# ----------------------------------------------------------------------
	def __get_current_future__(self):
		future = None
		loop   = self._get_local_loop()

		if loop is not None:
			task = asyncio.current_task(loop=loop)

			with self._lock:
				future = next((future for future, item in self._operations.items() if item is task), None)

			if future is None and task is not None:
				future = self._admit_awaitable(task)

		return future

	# Wait for every admitted or existing operation.
	# ----------------------------------------------------------------------
	@staticmethod
	def __await_all__(*operations):
		return Thread._wait_group(operations, True)

	# Wait for at least one admitted or existing operation.
	# ----------------------------------------------------------------------
	@staticmethod
	def __await_first__(*operations):
		return Thread._wait_group(operations, False)

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Give created and adopted destinations the same execution lifecycle.
	# ----------------------------------------------------------------------
	def _initialize(self, thread):
		self._owns_thread = thread is None
		self._thread      = thread
		self._runner      = asyncio.Runner(loop_factory=asyncio.new_event_loop)
		self._lock        = Lock()
		self._finished    = Future()
		self._operations  = {}
		self._state       = 'new'

	# Run the loop and drain admitted work before closing it.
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
						operations  = tuple(future for future, item in self._operations.items()
							if self._is_owned_operation(item))

					for future in operations:
						future.__request_cancel__()

					with self._lock:
						owned = {item for item in self._operations.values()
							if isinstance(item, asyncio.Future) and item.get_loop() is self._loop}

					other = asyncio.all_tasks(self._loop) - owned
					for task in other:
						self._cancel_native(task)

					tasks = owned | other
					if tasks:
						self._loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
		finally:
			self._finished.set_result(None)

	# Distinguish our loop's operations from those on externally served loops.
	# ----------------------------------------------------------------------
	def _is_owned_operation(self, item):
		if isinstance(item, tuple):
			result = item[0] is self._loop
		elif isinstance(item, asyncio.Future):
			result = item.get_loop() is self._loop
		else:
			result = True

		return result

	# Request cancellation only once on the native execution loop.
	# ----------------------------------------------------------------------
	@staticmethod
	def _cancel_native(task):
		if not task.done() and (not isinstance(task, asyncio.Task) or not task.cancelling()):
			task.cancel()

	# Retire an admitted operation and publish its outcome under the destination lock.
	# ----------------------------------------------------------------------
	def _finish(self, future, value=None, error=None):
		del self._operations[future]
		future.__finish_execution__(value, error)

	# Transfer a native awaitable's terminal outcome to its canonical handle.
	# ----------------------------------------------------------------------
	def _publish(self, future, task, coroutine=None):
		if coroutine is not None and getcoroutinestate(coroutine) == CORO_CREATED:
			coroutine.close()

		value = error = None
		try:
			value = task.result()
		except BaseException as failure:
			error = failure

		with self._lock:
			self._finish(future, value, error)

	# Establish execution identity before a custom factory can run user code eagerly.
	# ----------------------------------------------------------------------
	async def _execute_awaitable(self, future, value):
		with self._lock:
			self._operations[future] = asyncio.current_task()

		return await value

	# Record the awaitable before delivering a concurrent cancellation request.
	# ----------------------------------------------------------------------
	def _adopt(self, future, value):
		coroutine = None
		try:
			loop = asyncio.get_running_loop()
			if loop.get_task_factory() is not None and not asyncio.isfuture(value):
				coroutine = value if iscoroutine(value) else None
				value     = self._execute_awaitable(future, value)

			task = loop.create_task(value) if iscoroutine(value) else asyncio.ensure_future(value, loop=loop)
		except BaseException as error:
			if iscoroutine(value) and getcoroutinestate(value) == CORO_CREATED:
				value.close()

			if coroutine is not None and getcoroutinestate(coroutine) == CORO_CREATED:
				coroutine.close()

			with self._lock:
				self._finish(future, error=error)
		else:
			cancel = False
			with self._lock:
				if not isinstance(value, asyncio.Future) or task not in self._operations.values():
					self._operations[future] = task
					task.add_done_callback(partial(self._publish, future, coroutine=coroutine) if coroutine is not None else partial(self._publish, future))
					cancel = future.status == Future.CANCELLING
				else:
					self._finish(future, error=RuntimeError('Native execution already has an owner'))

			if cancel:
				self._cancel_native(task)

	# Claim queued work exactly once, deferring invocation until its deadline.
	# ----------------------------------------------------------------------
	def _execute(self, future, operation, args, kwargs, loop, deadline):
		claimed = False
		with self._lock:
			if future in self._operations:
				if loop is self._loop and self._state != 'started':
					self._finish(future, error=asyncio.CancelledError())
				elif deadline is not None and deadline > loop.time():
					self._operations[future] = loop, loop.call_at(deadline, self._execute, future, operation, args, kwargs, loop, None)
				else:
					self._operations[future] = None
					claimed                  = True

		if claimed:
			value = error = None
			try:
				value = operation(*args, **kwargs)
			except BaseException as failure:
				error = failure

			if error is None and isawaitable(value):
				self._adopt(future, value)
			else:
				with self._lock:
					self._finish(future, value, error)

	# Obtain the local running loop without taking ownership of its lifetime.
	# ----------------------------------------------------------------------
	def _get_local_loop(self):
		loop = None
		if current_thread() is self._thread:
			try:
				loop = asyncio.get_running_loop()
			except RuntimeError:
				loop = None

		return loop

	# Select the execution loop while holding the admission lock.
	# ----------------------------------------------------------------------
	def _get_submission_loop(self):
		loop = self._get_local_loop()
		if loop is None:
			if self._loop is None:
				self._loop = self._runner.get_loop()

			loop = self._loop

		return loop

	# Stop admission immediately; let the destination drain its owned work.
	# ----------------------------------------------------------------------
	def _request_stop(self):
		with self._lock:
			if self._state != 'new':
				if self._state == 'started':
					self._state = 'stopping'
					self._loop.call_soon_threadsafe(self._loop.stop)
			else:
				raise RuntimeError('Thread has not started')

	# Admit an awaitable on the calling loop without replacing an existing native Task.
	# ----------------------------------------------------------------------
	def _admit_awaitable(self, awaitable):
		future = Future.__create_engaged__(self, self._lock)
		with self._lock:
			self._operations[future] = None

		self._adopt(future, awaitable)
		return future

	# Observe the terminal state of either supported handle representation.
	# ----------------------------------------------------------------------
	@staticmethod
	def _is_terminal(item):
		return item.is_done() if isinstance(item, Future) else item.done()

	# Observe a group without cancelling its pending operations or observers.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _wait_group(operations, wait_all):
		loop       = asyncio.get_running_loop()
		unique     = dict.fromkeys(operations)
		coroutines = {item for item in unique if iscoroutine(item)}

		# A scheduled coroutine may still be CREATED until its Task first runs.
		if coroutines and any(task.get_coro() in coroutines for task in asyncio.all_tasks(loop)):
			raise TypeError('A coroutine already belongs to a Task')

		for operation in unique:
			if isinstance(operation, Future):
				operation.__check_execution__()
			elif isinstance(operation, asyncio.Future) and operation.get_loop() is loop:
				if operation is asyncio.current_task():
					raise RuntimeError('An operation cannot wait for itself')
			elif not (iscoroutine(operation) and getcoroutinestate(operation) == CORO_CREATED):
				raise TypeError('Expected a Future or fresh coroutine on the current loop')

		handles = {Thread.get_current()._admit_awaitable(item) if iscoroutine(item) else item for item in unique}
		pending = {item for item in handles if not Thread._is_terminal(item)}

		if pending and (wait_all or len(pending) == len(handles)):
			observed = {}
			try:
				for item in pending:
					observed[item] = item.__observe__() if isinstance(item, Future) else item

				await asyncio.wait(observed.values(), return_when=asyncio.ALL_COMPLETED if wait_all else asyncio.FIRST_COMPLETED)
			finally:
				for item, waiter in observed.items():
					if isinstance(item, Future):
						item.__unobserve__(waiter)

		done = {item for item in handles if Thread._is_terminal(item)}
		return done, handles - done

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Return the canonical execution destination for the main OS thread.
	# ----------------------------------------------------------------------
	@classmethod
	def get_main(cls) -> 'Thread':
		return cls._main

	# Return the canonical destination for the calling OS thread.
	# ----------------------------------------------------------------------
	@classmethod
	def get_current(cls) -> 'Thread':
		if current_thread() is main_thread():
			thread = cls._main
		else:
			thread = getattr(cls._current, 'thread', None)
			if thread is None:
				thread = object.__new__(cls)
				thread._initialize(current_thread())
				cls._current.thread = thread

		return thread

	# Launch a worker loop or serve an adopted destination on its own thread.
	# ----------------------------------------------------------------------
	def start(self) -> None:
		with self._lock:
			if self._state == 'new':
				if self._thread is None or current_thread() is self._thread:
					if self._get_local_loop() is None:
						self._loop  = self._loop or self._runner.get_loop()
						self._state = 'started'

						if self._thread is None:
							self._thread = NativeThread(target=self._serve, daemon=self._daemon)
							self._thread.start()
					else:
						raise RuntimeError('An adopted Thread cannot start inside a running loop')
				else:
					raise RuntimeError('An adopted Thread must start on its own OS thread')
			else:
				raise RuntimeError('Thread has already started')

		if current_thread() is self._thread:
			self._serve()

	# Admit an operation and install cancellation authority before publication.
	# ----------------------------------------------------------------------
	def run(
		self,
		operation : Callable,   # Callable producing a value or awaitable.
		*args,                  # Positional operation arguments.
		delay     : float = 0,  # Minimum delay before invocation.
		**kwargs                # Keyword operation arguments.
	) -> Future:
		if callable(operation):
			if isfinite(delay) and delay >= 0:
				with self._lock:
					if self._state in ('new', 'started'):
						loop     = self._get_submission_loop()
						future   = Future.__create_engaged__(self, self._lock)
						deadline = loop.time() + delay if delay else None
						schedule = loop.call_soon if current_thread() is self._thread else loop.call_soon_threadsafe

						self._operations[future] = loop, schedule(self._execute, future, operation, args, kwargs, loop, deadline)
					else:
						raise RuntimeError('Thread is stopping or stopped')
			else:
				raise ValueError('Thread delay must be finite and nonnegative')
		else:
			raise TypeError('Thread operation must be callable')

		return future

	# Request shutdown and wait externally for destination cleanup.
	# ----------------------------------------------------------------------
	def stop(self) -> None:
		if current_thread() is not self._thread:
			self._finished.__check_blocking__()

		self._request_stop()

		if current_thread() is not self._thread:
			self._finished.get_result()
			if self._owns_thread and self._thread.is_alive():
				self._thread.join()

	# Request shutdown without blocking the calling event loop.
	# ----------------------------------------------------------------------
	async def astop(self) -> None:
		self._request_stop()
		if current_thread() is not self._thread:
			await self._finished.aget_result()
			if self._owns_thread and self._thread.is_alive():
				await asyncio.to_thread(self._thread.join)


# Establish the canonical main destination without allocating an event loop.
# ------------------------------------------------------------------------------
Thread._main = object.__new__(Thread)
Thread._main._initialize(main_thread())
