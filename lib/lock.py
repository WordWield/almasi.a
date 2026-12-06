# ==============================================================================
# LOCK
# ==============================================================================
# PURPOSE:
# Protect one critical section across synchronous and asynchronous executions.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Exclusive ownership and atomic acquisition/release.
# Delegates: Independent waiting and cancellation to Future.
# ==============================================================================

import asyncio

from threading import Lock as NativeLock, current_thread

from .future import Future


class Lock:

	_guard    = None  # Protects the short ownership transition.
	_owner    = None  # Native task or OS thread holding the critical section.
	_released = None  # Shared notification of the current ownership ending.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Create an independent mutual exclusion domain.
	# ----------------------------------------------------------------------
	def __init__(self):
		self._guard = NativeLock()

	# Acquire without blocking a running event loop.
	# ----------------------------------------------------------------------
	def __enter__(self):
		owner   = self._get_owner()
		waiting = self._claim(owner)

		while waiting is not None:
			waiting.get_result()
			waiting = self._claim(owner)

		return self

	# Release only from the execution that entered the context.
	# ----------------------------------------------------------------------
	def __exit__(
		self,
		exc_type,  # Exception type, if any.
		exc,       # Exception, if any.
		traceback  # Exception traceback, if any.
	):
		self._release()

	# Acquire the same ownership without blocking the event loop.
	# ----------------------------------------------------------------------
	async def __aenter__(self):
		owner   = self._get_owner()
		waiting = self._claim(owner)

		while waiting is not None:
			await waiting.aget_result()
			waiting = self._claim(owner)

		return self

	# Release without suspending or introducing a cancellation point.
	# ----------------------------------------------------------------------
	async def __aexit__(
		self,
		exc_type,  # Exception type, if any.
		exc,       # Exception, if any.
		traceback  # Exception traceback, if any.
	):
		self._release()

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Identify the executing task, or the OS thread outside a task.
	# ----------------------------------------------------------------------
	@staticmethod
	def _get_owner():
		try:
			task = asyncio.current_task()
		except RuntimeError:
			task = None

		return task if task is not None else current_thread()

	# Claim unowned state or observe the current owner's eventual release.
	# ----------------------------------------------------------------------
	def _claim(self, owner):
		with self._guard:
			if self._owner is None:
				self._owner = owner
				waiting     = None
			elif self._owner is not owner:
				if self._released is None:
					self._released = Future()

				waiting = self._released
			else:
				raise RuntimeError('Lock is not reentrant')

		return waiting

	# End ownership atomically; wake observers without granting ownership.
	# ----------------------------------------------------------------------
	def _release(self):
		with self._guard:
			if self._owner is self._get_owner():
				released       = self._released
				self._owner    = None
				self._released = None
			else:
				raise RuntimeError('Lock belongs to another execution')

		if released is not None:
			released.set_result(None)
