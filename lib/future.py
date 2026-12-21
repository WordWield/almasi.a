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

import almasi


class Future:

	FREE       = 'FREE'        # Independent result without an execution commitment.
	ENGAGED    = 'ENGAGED'     # Accepted execution whose outcome is not terminal.
	CANCELLING = 'CANCELLING'  # Cancellation requested but not yet confirmed.
	CANCELLED  = 'CANCELLED'   # Execution withdrawn or ended by cancellation.
	FAILED     = 'FAILED'      # Execution ended by raising an exception.
	SUCCEEDED  = 'SUCCEEDED'   # Successfully published result.

	_terminal = frozenset((CANCELLED, FAILED, SUCCEEDED))  # Immutable outcome states.

	_lock      = None  # Independent or owner-shared lifecycle and observation lock.
	_condition = None  # Allocated only when a synchronous consumer must wait.
	_status    = None  # Sole authoritative lifecycle status.
	_value     = None  # Terminal outcome or, while cancelling, the first cancellation reason.
	_owner     = None  # Execution owner until terminal publication.
	_waiters   = None  # Independent asynchronous terminal observers, allocated on demand.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Create an independent unresolved outcome.
	# ----------------------------------------------------------------------
	def __init__(self):
		self._lock   = Lock()
		self._status = self.FREE

	# Share the owner's admission lock so execution and outcome retire atomically.
	# ----------------------------------------------------------------------
	@classmethod
	def __create_engaged__(cls, owner, lock):
		future         = cls.__new__(cls)
		future._lock   = lock
		future._owner  = owner
		future._status = cls.ENGAGED
		return future

	def __await__(self):
		return self.aget_result().__await__()

	# Publish owned execution's actual outcome while its shared lock is held.
	# ----------------------------------------------------------------------
	def __finish_execution__(self, value=None, error=None):
		if self._status in (self.ENGAGED, self.CANCELLING):
			if error is None:
				self._publish(self.SUCCEEDED, value)
			elif isinstance(error, asyncio.CancelledError):
				self._publish(self.CANCELLED, self._value if self._value is not None else error)
			else:
				self._publish(self.FAILED, error)
		else:
			raise RuntimeError('Future has no unfinished execution')

	# Observe terminal publication without giving the observer cancellation authority.
	# ----------------------------------------------------------------------
	def __observe__(self):
		waiter = asyncio.get_running_loop().create_future()

		with self._lock:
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
		if self._waiters is not None:
			with self._lock:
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
		try:
			loop = asyncio.get_running_loop()
		except RuntimeError:
			loop = None

		if loop is not None and not self.is_done():
			raise RuntimeError('Use asynchronous waiting inside an event loop')

	# Request cancellation once, atomically with withdrawal or delivery by the owner.
	# ----------------------------------------------------------------------
	def __request_cancel__(self, exception=None):
		if exception is None or isinstance(exception, BaseException):
			if not self.is_done():
				with self._lock:
					if self._status == self.FREE:
						self._publish(self.CANCELLED, exception if exception is not None else asyncio.CancelledError())
					elif self._status == self.ENGAGED:
						self._value  = exception
						self._status = self.CANCELLING
						self._owner.__request_cancel__(self)
		else:
			raise TypeError('Cancellation reason must be an exception or None')

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Publish once under the lifecycle lock and notify each independent observer.
	# ----------------------------------------------------------------------
	def _publish(self, status, value):
		self._value   = value
		self._owner   = None
		waiters       = self._waiters
		self._waiters = None
		self._status  = status

		if self._condition is not None:
			self._condition.notify_all()
			self._condition = None
		if waiters:
			try:
				loop = asyncio.get_running_loop()
			except RuntimeError:
				loop = None
			for waiter in waiters:
				owner = waiter.get_loop()
				if owner is loop:
					self._notify(waiter)
				else:
					try:
						owner.call_soon_threadsafe(self._notify, waiter)
					except RuntimeError:
						if not owner.is_closed():
							raise

	# Wake an observer only if its own wait has not been abandoned.
	# ----------------------------------------------------------------------
	@staticmethod
	def _notify(waiter):
		if not waiter.done():
			waiter.set_result(None)

	# Wait for publication without consuming or changing the outcome.
	# ----------------------------------------------------------------------
	def _wait(self, timeout=None):
		with self._lock:
			if not self.is_done():
				if self._condition is None:
					self._condition = Condition(self._lock)

				if not self._condition.wait_for(self.is_done, timeout):
					raise TimeoutError('Future result is not ready')

	# Wait independently from other consumers and the underlying execution.
	# ----------------------------------------------------------------------
	async def _await(self, timeout=None):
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

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Obtain the canonical Future of the current execution.
	# ----------------------------------------------------------------------
	@staticmethod
	def get_current() -> 'Future | None':
		try:
			loop = asyncio.get_running_loop()
		except RuntimeError:
			future = None
		else:
			future = almasi.a.Thread.get_current().__get_current_future__(loop)

		return future

	@property
	def status(self):
		return self._status

	# Report whether actual terminal publication has occurred.
	# ----------------------------------------------------------------------
	def is_done(self) -> bool:
		return self._status in self._terminal

	# Publish a successful independent result without changing any terminal outcome.
	# ----------------------------------------------------------------------
	def set_result(
		self,
		value  # Any successful value.
	) -> None:
		with self._lock:
			if self._status == self.FREE:
				self._publish(self.SUCCEEDED, value)
			elif self._status not in self._terminal:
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
			self.__check_execution__()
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
			await almasi.a.Thread.__await_all__(self, cancel_on_error=True)
