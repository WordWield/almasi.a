# ==============================================================================
# STREAM
# ==============================================================================
# PURPOSE:
# Transfer typed values to one asynchronous consumer in admission order.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Buffered values and terminal outcome within one event loop.
# Delegates: Execution, source observation and consumer lifetime to their owners.
# ==============================================================================

from asyncio         import Event
from collections     import deque
from collections.abc import AsyncIterator


class Stream:

	_DEFAULT_ELEMENT_TYPE = bytes                               # Default channel element type.
	_ITERATION_ERRORS     = (StopIteration, StopAsyncIteration)  # Reserved iteration control.

	_element_type = None   # Type admitted by this channel.
	_queue        = None   # Pending values in admission order.
	_ready        = None   # Notification of new data or completion.
	_is_streaming = True   # Whether further values may be admitted.
	_is_iterated  = False  # Whether the sole consumer has begun iteration.
	_error        = None   # Original terminal error, if any.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Create an unbounded channel for a single event loop and consumer.
	# ----------------------------------------------------------------------
	def __init__(
		self,
		element_type : type = _DEFAULT_ELEMENT_TYPE  # Runtime type of admitted values.
	):
		if isinstance(element_type, type):
			self._element_type = element_type
			self._queue        = deque()
			self._ready        = Event()
		else:
			raise TypeError('element_type must be a type')

	# Admit a value without blocking or copying it.
	# ----------------------------------------------------------------------
	def __call__(
		self,
		value  # Value matching the declared element type.
	) -> None:
		if self._is_streaming:
			if isinstance(value, self._element_type):
				self._queue.append(value)
				self._ready.set()
			else:
				raise TypeError('Invalid stream element type')
		else:
			raise RuntimeError('Stream ended')

	# Drain admitted values before exposing the first terminal outcome.
	# ----------------------------------------------------------------------
	async def __aiter__(self) -> AsyncIterator:
		if not self._is_iterated:
			self._is_iterated = True

			while True:
				if self._queue:
					yield self._queue.popleft()
				elif self._is_streaming:
					self._ready.clear()
					await self._ready.wait()
				elif self._error is None:
					break
				else:
					raise self._error
		else:
			raise RuntimeError('Stream already consumed')

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Expose the channel's immutable declared element type.
	# ----------------------------------------------------------------------
	@property
	def type(self) -> type:
		return self._element_type

	# Complete the channel once and wake an idle consumer.
	# ----------------------------------------------------------------------
	def end(
		self,
		error : BaseException | None = None  # Original terminal failure, if any.
	) -> None:
		if self._is_streaming:
			is_valid = error is None or (
				isinstance(error, BaseException) and not isinstance(error, self._ITERATION_ERRORS)
			)

			if is_valid:
				self._error        = error
				self._is_streaming = False
				self._ready.set()
			else:
				raise TypeError('error must be None or a non-iteration exception')
