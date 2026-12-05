# ==============================================================================
# FUTURE
# ==============================================================================
# PURPOSE:
# Expose operation results and actual execution completion to callers.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Result and execution completion waiting.
# Delegates: Result state, cancellation and synchronous waiting to Future.
# ==============================================================================

import asyncio

from concurrent.futures import Future as NativeFuture


class Future(NativeFuture):

	_execution_lock = None  # Owner's lock protecting unfinished execution.
	_completion     = None  # Lazy notification of actual execution completion.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Wait without blocking the event loop of an asynchronous caller.
	# ----------------------------------------------------------------------
	def __await__(self):
		return asyncio.wrap_future(self).__await__()

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Observe execution independently of result cancellation.
	# ----------------------------------------------------------------------
	def _get_completion(self):
		lock   = self._execution_lock
		result = self

		if lock is not None:
			with lock:
				if self._execution_lock is not None:
					if self._completion is None:
						self._completion = NativeFuture()

					result = self._completion

		return result

	# Retrieve bridge exceptions without changing the underlying result.
	# ----------------------------------------------------------------------
	@staticmethod
	def _consume_error(future):
		if not future.cancelled():
			future.exception()

	# Observe executions without cancelling them or raising their result errors.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _wait(futures, await_all):
		loop     = asyncio.get_running_loop()
		observed = {}

		for future in set(futures):
			if isinstance(future, Future):
				waiter = asyncio.wrap_future(future._get_completion())
				waiter.add_done_callback(Future._consume_error)
			elif isinstance(future, asyncio.Future) and future.get_loop() is loop:
				waiter = future
			else:
				raise TypeError('Expected an Almasi Future or a native Future on the current loop')

			observed[waiter] = future

		if observed:
			done, pending = await asyncio.wait(
				observed,
				return_when=asyncio.ALL_COMPLETED if await_all else asyncio.FIRST_COMPLETED
			)
			result = (
				{observed[item] for item in done},
				{observed[item] for item in pending}
			)
		else:
			result = set(), set()

		return result


	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Wait until every supplied execution has finished.
	# ----------------------------------------------------------------------
	@staticmethod
	def await_all(
		*futures : 'Future | asyncio.Future'  # Existing executions to observe.
	):
		return Future._wait(futures, True)

	# Wait until at least one supplied execution has finished.
	# ----------------------------------------------------------------------
	@staticmethod
	def await_first(
		*futures : 'Future | asyncio.Future'  # Existing executions to observe.
	):
		return Future._wait(futures, False)


# Bind a result to its owner without allocating another Future.
# ------------------------------------------------------------------------------
def _execution_future(lock):
	future = Future()
	future._execution_lock = lock

	return future


# Publish execution completion only after the operation and its cleanup end.
# ------------------------------------------------------------------------------
def _finish_execution(future):
	lock = future._execution_lock

	with lock:
		completion = future._completion

		future._execution_lock = None
		future._completion     = None

	if completion is not None:
		completion.set_result(None)
