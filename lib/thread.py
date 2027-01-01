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
	_finished    = None   # Owned lifetime, also the handle of the optional root operation.
	_outcome     = None   # Root result and error retained until loop retirement.
	_operations  = None   # Future to queued handle, executing None, coroutine or native awaitable.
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
		if future is self._finished and future not in self._operations:
			self._stop_loop()
		else:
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
				item = self._operations.get(future, self)
				if future is self._finished:
					result = True
				elif item is None:
					result = asyncio.current_task() is None
				elif type(item) is not tuple:
					if isinstance(item, asyncio.Task):
						result = asyncio.current_task(loop=item.get_loop()) is item
					elif iscoroutine(item):
						task   = asyncio.current_task()
						result = task is not None and task.get_coro() is item

		return result

	# Return the current execution's handle, admitting an external Task on demand.
	# ----------------------------------------------------------------------
	def __get_current_future__(self, loop):
		future    = None
		task      = asyncio.current_task(loop=loop)
		coroutine = task.get_coro() if task is not None else None

		with self._lock:
			for candidate, item in self._operations.items():
				if item is task or (coroutine is not None and item is coroutine):
					future = candidate
					break

		if future is None and task is not None:
			future = self._admit_awaitable(task, loop)

		return future

	# Wait for every admitted or existing operation.
	# ----------------------------------------------------------------------
	@staticmethod
	def __await_all__(
		*operations,                         # Existing handles or fresh coroutines.
		timeout         : float | None = None,  # Maximum observation time in seconds.
		cancel_on_error : bool         = False  # Cancel unfinished work if waiting raises.
	):
		return Thread._wait_group(operations, True, timeout=timeout, cancel_on_error=cancel_on_error)

	# Wait for at least one admitted or existing operation.
	# ----------------------------------------------------------------------
	@staticmethod
	def __await_first__(
		*operations,                         # Existing handles or fresh coroutines.
		timeout         : float | None = None,   # Maximum observation time in seconds.
		cancel_on_error : bool         = False,  # Cancel unfinished work if waiting raises.
		cancel_others   : bool         = False   # Cancel unfinished work after first completion.
	):
		return Thread._wait_group(operations, False, timeout=timeout,
			cancel_on_error=cancel_on_error, cancel_others=cancel_others)

	# Cancel a group and wait for actual completion.
	# ----------------------------------------------------------------------
	@staticmethod
	async def __cancel_all__(*futures: Future) -> None:
		await Thread.__await_all__(*(future.acancel() for future in futures))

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
		self._finished    = Future.__create_engaged__(self, self._lock)
		self._operations  = {}
		self._outcome     = (None, None)
		self._state       = 'new'

	# Run the loop and drain admitted work before closing it.
	# ----------------------------------------------------------------------
	def _serve(self):
		self._current.thread = self
		failure = None

		try:
			with self._runner:
				try:
					while True:
						try:
							self._loop.run_forever()
						except BaseException as error:
							if failure is None:
								failure = error

						with self._lock:
							has_root = self._finished in self._operations

						if has_root:
							self._finished.__request_cancel__()
						else:
							break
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

				if failure is not None:
					raise failure
		except BaseException as error:
			failure = error
			raise
		finally:
			with self._lock:
				value, error = self._outcome
				self._finished.__finish_execution__(value, failure if failure is not None else error)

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

		if future is self._finished:
			self._outcome = value, error
			self._stop_loop()
		else:
			future.__finish_execution__(value, error)

	# Transfer a native awaitable's terminal outcome to its canonical handle.
	# ----------------------------------------------------------------------
	def _publish(self, future, task):
		value = error = None
		try:
			value = task.result()
		except BaseException as failure:
			error = failure

		with self._lock:
			self._finish(future, value, error)

	# Give a generic awaitable a native coroutine identity when a factory needs one.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _await_value(value):
		return await value

	# Record the awaitable before delivering a concurrent cancellation request.
	# ----------------------------------------------------------------------
	def _adopt(self, future, value, loop):
		try:
			is_coroutine = iscoroutine(value)
			if is_coroutine:
				if loop.get_task_factory() is not None:
					with self._lock:
						self._operations[future] = value

				task = loop.create_task(value)
			else:
				if loop.get_task_factory() is not None and not asyncio.isfuture(value):
					value        = self._await_value(value)
					is_coroutine = True
					with self._lock:
						self._operations[future] = value

				task = asyncio.ensure_future(value, loop=loop)
		except BaseException as error:
			if iscoroutine(value) and getcoroutinestate(value) == CORO_CREATED:
				value.close()

			with self._lock:
				self._finish(future, error=error)
		else:
			cancel = False
			with self._lock:
				if is_coroutine or not isinstance(value, asyncio.Future) or task not in self._operations.values():
					self._operations[future] = task
					task.add_done_callback(partial(self._publish, future))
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
					self._operations[future] = loop, loop.call_at(
						deadline, self._execute, future, operation, args, kwargs, loop, None
					)
				else:
					self._operations[future] = None
					claimed                  = True

		if claimed:
			value = error = None
			try:
				value = operation(*args, **kwargs)
			except BaseException as failure:
				error = failure

			if error is None and isawaitable(value) and not isinstance(value, Future):
				self._adopt(future, value, loop)
			else:
				with self._lock:
					self._finish(future, value, error)

	# Obtain the calling loop without taking ownership of its lifetime.
	# ----------------------------------------------------------------------
	@staticmethod
	def _get_running_loop():
		try:
			loop = asyncio.get_running_loop()
		except RuntimeError:
			loop = None

		return loop

	# Select the execution loop while holding the admission lock.
	# ----------------------------------------------------------------------
	def _get_submission_loop(self, is_local):
		loop = self._get_running_loop() if is_local else None
		if loop is None:
			if self._loop is None:
				self._loop = self._runner.get_loop()

			loop = self._loop

		return loop

	# Stop admission immediately; let the destination drain its owned work.
	# ----------------------------------------------------------------------
	def _request_stop(self):
		with self._lock:
			has_started = self._state != 'new'

		if has_started:
			self._finished.__request_cancel__()
		else:
			raise RuntimeError('Thread has not started')

	# Request native loop retirement under the lifecycle lock.
	# ----------------------------------------------------------------------
	def _stop_loop(self):
		if self._state == 'started':
			self._state = 'stopping'
			self._loop.call_soon_threadsafe(self._loop.stop)

	# Admit an awaitable on the calling loop without replacing an existing native Task.
	# ----------------------------------------------------------------------
	def _admit_awaitable(self, awaitable, loop):
		future = Future.__create_engaged__(self, self._lock)
		with self._lock:
			self._operations[future] = None

		self._adopt(future, awaitable, loop)
		return future

	# Observe the terminal state of either supported handle representation.
	# ----------------------------------------------------------------------
	@staticmethod
	def _is_terminal(item):
		return item.is_done() if isinstance(item, Future) else item.done()

	# Observe group completion and apply explicitly authorized cancellation.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _wait_group(operations, wait_all, timeout=None, cancel_on_error=False, cancel_others=False):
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

		handles = {Thread.get_current()._admit_awaitable(item, loop) if iscoroutine(item) else item
			for item in unique}
		pending = {item for item in handles if not Thread._is_terminal(item)}

		wait = wait_all or len(pending) == len(handles)
		if pending and (wait or cancel_others):
			observed = {}
			failure  = None
			try:
				try:
					for item in pending:
						observed[item] = item.__observe__() if isinstance(item, Future) else item

					if wait:
						completed, _ = await asyncio.wait(observed.values(), timeout=timeout, return_when=(
							asyncio.ALL_COMPLETED if wait_all else asyncio.FIRST_COMPLETED))

						cancel_others = cancel_others and bool(completed)
				except BaseException as error:
					if cancel_on_error:
						failure = error
					else:
						raise

				if failure is not None or cancel_others:
					try:
						for item in pending:
							if isinstance(item, Future):
								item.__request_cancel__()
							else:
								Thread._cancel_native(item)

						while True:
							try:
								if len(observed) != len(pending):
									await Thread._wait_group(pending, True)
								elif any(not waiter.done() for waiter in observed.values()):
									await asyncio.wait(observed.values())
								break
							except asyncio.CancelledError as error:
								if failure is None:
									failure = error
					finally:
						if failure is not None:
							raise failure
			finally:
				for item, waiter in observed.items():
					if isinstance(item, Future):
						item.__unobserve__(waiter)

		done = {item for item in handles if Thread._is_terminal(item)}
		return done, handles - done

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Execute one operation on a private worker and await its actual termination.
	# ----------------------------------------------------------------------
	@classmethod
	async def run_in_thread(
		cls,
		method : Callable,  # Callable producing a value or awaitable.
		/,                  # Preserve all caller-supplied keyword names.
		*args,              # Positional operation arguments.
		**kwargs            # Keyword operation arguments.
	):
		worker          = cls()
		lifetime_future = worker.start(partial(method, *args, **kwargs))

		try:
			result = await lifetime_future
		finally:
			await worker.astop()

		return result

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

	# Start a destination whose optional root operation determines its lifetime.
	# ----------------------------------------------------------------------
	def start(
		self,
		operation : Callable | None = None  # Root callable, or None for an independently serving destination.
	) -> Future:
		if operation is None or callable(operation):
			with self._lock:
				if self._state == 'new':
					if self._thread is None or current_thread() is self._thread:
						if self._thread is None or self._get_running_loop() is None:
							self._loop  = self._loop or self._runner.get_loop()
							self._state = 'started'
							serve       = self._thread is not None

							if operation is not None:
								handle = self._loop.call_soon(self._execute, self._finished, operation,
									(), {}, self._loop, None)
								self._operations[self._finished] = self._loop, handle

							if self._thread is None:
								self._thread = NativeThread(target=self._serve, daemon=self._daemon)
								self._thread.start()
						else:
							raise RuntimeError('An adopted Thread cannot start inside a running loop')
					else:
						raise RuntimeError('An adopted Thread must start on its own OS thread')
				elif self._state == 'started' and operation is None:
					serve = False
				else:
					raise RuntimeError('Thread has already started')
		else:
			raise TypeError('Thread root operation must be callable or None')

		if serve:
			self._serve()

		return self._finished

	# Schedule a synchronous callback without taking the admission lock or owning its outcome.
	# ----------------------------------------------------------------------
	def defer(
		self,
		operation : Callable,  # Synchronous callback on the owned loop.
		/,
		*args                  # Positional callback arguments.
	) -> None:
		if self._state == 'started':
			self._loop.call_soon_threadsafe(operation, *args)
		else:
			raise RuntimeError('Thread is not serving')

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
						is_local = current_thread() is self._thread
						loop     = self._get_submission_loop(is_local)
						future   = Future.__create_engaged__(self, self._lock)
						deadline = loop.time() + delay if delay else None
						schedule = loop.call_soon if is_local else loop.call_soon_threadsafe

						self._operations[future] = loop, schedule(
							self._execute, future, operation, args, kwargs, loop, deadline
						)
					else:
						future = Future()
						future.cancel()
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
			self._finished.cancel()

			if self._owns_thread and self._thread.is_alive():
				self._thread.join()

			if self._finished.status == Future.FAILED:
				self._finished.get_result()

	# Request shutdown without blocking the calling event loop.
	# ----------------------------------------------------------------------
	async def astop(self) -> None:
		self._request_stop()
		if current_thread() is not self._thread:
			cancelled = None

			while True:
				try:
					await self._finished.acancel()

					if self._owns_thread and self._thread.is_alive():
						await asyncio.to_thread(self._thread.join)

					break
				except asyncio.CancelledError as error:
					cancelled = error

			if self._finished.status == Future.FAILED:
				await self._finished

			if cancelled is not None:
				raise cancelled


# Establish the canonical main destination without allocating an event loop.
# ------------------------------------------------------------------------------
Thread._main = object.__new__(Thread)
Thread._main._initialize(main_thread())
