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

from concurrent.futures import Future as NativeFuture, InvalidStateError
from contextlib         import suppress
from threading          import Lock


class Future(NativeFuture):

	_is_executing = False  # Whether a scheduled operation still owns this result.
	_completion   = None   # Lazy notification for observers of unfinished execution.

	_completion_lock = Lock()                       # Serialize installation and release of completion notifications.
	_publication     = suppress(InvalidStateError)  # Tolerate cancellation winning before result publication.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Wait without blocking the event loop of an asynchronous caller.
	# ----------------------------------------------------------------------
	def __await__(self):
		return asyncio.wrap_future(self).__await__()

	# Mark a scheduled result before exposing it to any caller.
	# ----------------------------------------------------------------------
	def __track_execution__(
		self
	) -> None:
		self._is_executing = True

	# Publish the outcome and release observers after the operation has ended.
	# ----------------------------------------------------------------------
	def __finish_execution__(
		self,
		value = None,  # Value returned by the finished operation.
		error = None   # Exception raised by the finished operation.
	) -> None:
		self._is_executing = False

		try:
			with self._publication:
				if error is None:
					self.set_result(value)
				elif isinstance(error, asyncio.CancelledError):
					self.cancel()
				else:
					self.set_exception(error)
		finally:
			if self._completion is not None:
				with self._completion_lock:
					completion       = self._completion
					self._completion = None

				if completion is not None:
					completion.set_result(None)

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Observe execution independently of result cancellation.
	# ----------------------------------------------------------------------
	def _get_completion(self):
		result = self

		if self._is_executing:
			with self._completion_lock:
				if self._is_executing:
					if self._completion is None:
						self._completion = NativeFuture()

						# If publication overtook installation, observe the result instead.
						if not self._is_executing:
							self._completion = None

					if self._completion is not None:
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
