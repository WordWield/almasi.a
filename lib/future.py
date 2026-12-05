# ==============================================================================
# FUTURE
# ==============================================================================
# PURPOSE:
# Represent one eventual outcome and the cancellation of its owned execution.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Outcome, lifecycle transitions and independent result observation.
# Delegates: Execution admission, termination and cleanup to its owner.
# ==============================================================================

import asyncio

from threading import Condition, Lock


class Future:

	FREE       = 'FREE'        # Independent result without an execution commitment.
	ENGAGED    = 'ENGAGED'     # Accepted execution whose outcome is not terminal.
	CANCELLING = 'CANCELLING'  # Cancellation requested but not yet confirmed.
	CANCELLED  = 'CANCELLED'   # Execution withdrawn or ended by cancellation.
	FAILED     = 'FAILED'      # Execution ended by raising an exception.
	SUCCEEDED  = 'SUCCEEDED'   # Successfully published result.

	_terminal = frozenset((CANCELLED, FAILED, SUCCEEDED))  # Immutable outcome states.

	_condition = None  # Synchronizes lifecycle publication and synchronous observers.
	_status    = None  # Sole authoritative lifecycle status.
	_value     = None  # Successful value or terminal exception.
	_reason    = None  # Reason supplied by the first cancellation request.
	_owner     = None  # Execution owner until terminal publication.
	_waiters   = None  # Independent asynchronous terminal observers, allocated on demand.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Create an independent unresolved outcome.
	# ----------------------------------------------------------------------
	def __init__(self):
		self._condition = Condition(Lock())
		self._status    = self.FREE

	# Bind the execution owner before exposing an admitted Future.
	# ----------------------------------------------------------------------
	def __engage__(self, owner):
		self._owner  = owner
		self._status = self.ENGAGED

	# Publish the actual outcome only after owned execution has ended.
	# ----------------------------------------------------------------------
	def __finish_execution__(self, value=None, error=None):
		with self._condition:
			if self._status in (self.ENGAGED, self.CANCELLING):
				if error is None:
					self._publish(self.SUCCEEDED, value)
				elif isinstance(error, asyncio.CancelledError):
					self._publish(self.CANCELLED, self._reason if self._reason is not None else error)
				else:
					self._publish(self.FAILED, error)
			else:
				raise RuntimeError('Future has no unfinished execution')

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Publish once under the condition and notify each independent observer.
	# ----------------------------------------------------------------------
	def _publish(self, status, value):
		self._value   = value
		self._status  = status
		self._owner   = None
		self._reason  = None
		waiters       = self._waiters
		self._waiters = None

		self._condition.notify_all()
		if waiters:
			try:
				loop = asyncio.get_running_loop()
			except RuntimeError:
				loop = None
			for waiter in waiters:
				self._notify_waiter(waiter, loop)

	# Notify directly on the calling loop and marshal only cross-loop observation.
	# ----------------------------------------------------------------------
	@staticmethod
	def _notify_waiter(waiter, current_loop):
		loop = waiter.get_loop()
		if loop is current_loop:
			Future._notify(waiter)
		else:
			try:
				loop.call_soon_threadsafe(Future._notify, waiter)
			except RuntimeError:
				if not loop.is_closed():
					raise

	# Wake an observer only if its own wait has not been abandoned.
	# ----------------------------------------------------------------------
	@staticmethod
	def _notify(waiter):
		if not waiter.done():
			waiter.set_result(None)

	# Observe terminal publication without giving the observer cancellation authority.
	# ----------------------------------------------------------------------
	def __observe__(self):
		waiter = asyncio.get_running_loop().create_future()

		with self._condition:
			if self._status in self._terminal:
				waiter.set_result(None)
			else:
				if self._waiters is None:
					self._waiters = set()
				self._waiters.add(waiter)

		return waiter

	# Remove an abandoned or satisfied observation.
	# ----------------------------------------------------------------------
	def __unobserve__(self, waiter):
		with self._condition:
			if self._waiters is not None:
				self._waiters.discard(waiter)

	# Reject waiting on the operation that must itself publish the outcome.
	# ----------------------------------------------------------------------
	def __check_execution__(self):
		owner = self._owner
		if owner is not None and owner.__is_current_execution__(self):
			raise RuntimeError('An operation cannot wait for its own completion')

	# Prevent a pending synchronous wait from blocking its event loop.
	# ----------------------------------------------------------------------
	def __check_blocking__(self):
		self.__check_execution__()
		try:
			loop = asyncio.get_running_loop()
		except RuntimeError:
			loop = None

		if loop is not None and not self.is_done():
			raise RuntimeError('Use asynchronous waiting inside an event loop')

	# Wait for publication without consuming or changing the outcome.
	# ----------------------------------------------------------------------
	def _wait(self, timeout=None):
		with self._condition:
			if not self._condition.wait_for(self.is_done, timeout):
				raise TimeoutError('Future result is not ready')

	# Wait independently from other consumers and the underlying execution.
	# ----------------------------------------------------------------------
	async def _await(self, timeout=None):
		self.__check_execution__()
		waiter = self.__observe__()

		try:
			if timeout is None:
				await waiter
			else:
				await asyncio.wait_for(waiter, timeout)
		finally:
			self.__unobserve__(waiter)

	# Return a successful value or propagate the terminal exception.
	# ----------------------------------------------------------------------
	def _get_outcome(self):
		if self._status == self.SUCCEEDED:
			result = self._value
		else:
			raise self._value

		return result

	# Request cancellation once without holding the Future lock across ownership.
	# ----------------------------------------------------------------------
	def __request_cancel__(self, exception=None):
		if exception is None or isinstance(exception, BaseException):
			owner = None
			with self._condition:
				if self._status == self.FREE:
					self._publish(self.CANCELLED, exception if exception is not None else asyncio.CancelledError())
				elif self._status == self.ENGAGED:
					self._reason = exception
					self._status = self.CANCELLING
					owner = self._owner

			if owner is not None:
				owner.__request_cancel__(self)
		else:
			raise TypeError('Cancellation reason must be an exception or None')

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	@property
	def status(self):
		return self._status

	# Report whether actual terminal publication has occurred.
	# ----------------------------------------------------------------------
	def is_done(self) -> bool:
		return self._status in self._terminal

	# Publish a successful independent result, including exception objects.
	# ----------------------------------------------------------------------
	def set_result(
		self,
		value  # Any successful value.
	) -> None:
		with self._condition:
			if self._status == self.FREE:
				self._publish(self.SUCCEEDED, value)
			else:
				raise RuntimeError('Only a free Future accepts a public result')

	# Obtain the outcome without changing it.
	# ----------------------------------------------------------------------
	def get_result(
		self,
		timeout=None  # Maximum wait in seconds, or None.
	):
		if not self.is_done():
			if timeout != 0:
				self.__check_blocking__()

			self._wait(timeout)
		return self._get_outcome()

	# Obtain the same outcome without blocking the calling event loop.
	# ----------------------------------------------------------------------
	async def aget_result(
		self,
		timeout=None  # Maximum wait in seconds, or None.
	):
		if not self.is_done():
			await self._await(timeout)

		return self._get_outcome()

	# Request cancellation and wait for the execution owner's actual outcome.
	# ----------------------------------------------------------------------
	def cancel(
		self,
		exception=None  # Optional cancellation reason, not exception injection.
	) -> None:
		if self._status != self.FREE and not self.is_done():
			self.__check_blocking__()

		self.__request_cancel__(exception)
		if not self.is_done():
			self._wait()

	# Request cancellation and wait without blocking the calling event loop.
	# ----------------------------------------------------------------------
	async def acancel(
		self,
		exception=None  # Optional cancellation reason, not exception injection.
	) -> None:
		self.__check_execution__()
		self.__request_cancel__(exception)

		if not self.is_done():
			await self._await()
