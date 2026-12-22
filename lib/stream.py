# ==============================================================================
# STREAM
# ==============================================================================
# PURPOSE:
# Append binary data, read independent byte ranges and follow appended bytes.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Byte-oriented append, range access and independent live readers.
# Delegates: Filesystem identity and subscription to File.
# ==============================================================================

import os
import sys
from collections.abc import AsyncIterator
from contextlib      import suppress
from functools       import partial
from threading       import Lock

from .change_queue import ChangeQueue
from .file         import File
from .future       import Future


class Stream(File):

	_CHUNK_SIZE   = 65536  # Maximum bytes delivered in one iteration.
	_READ_TIMEOUT = 1      # Recheck if the physical observer misses a write.

	_metadata_queue = None  # Shared metadata updates for open-file writes.
	_metadata_lock  = Lock()  # Serialize creation of the shared metadata queue.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Keep file handles lazy so namespace discovery never opens a file.
	# ----------------------------------------------------------------------
	def __init__(
		self,
		lib,                 # Library supplying the physical file.
		path,                # Existing stream file path.
		route,               # Logical namespace route.
		load_method = None,  # Inherited File read callback.
		hash_method = None   # Inherited File hash callback.
	):
		super().__init__(lib, path, route, load_method, hash_method)

		self._reader = None
		self._writer = None
		self._lock   = Lock()

	# Follow the file independently until the consumer closes its iterator.
	# ----------------------------------------------------------------------
	async def __aiter__(self) -> AsyncIterator[bytes]:
		wake_futures = [Future()]

		with open(self.get_path(), 'rb') as source:
			resource = self.subscribe(partial(self._notify, wake_futures))

			try:
				while True:
					wake_futures[0] = Future()
					data            = source.read(self._CHUNK_SIZE)

					if data:
						yield data
					else:
						try:
							await wake_futures[0].aget_result(timeout=self._READ_TIMEOUT)
						except TimeoutError:
							wake_futures[0].cancel()
			finally:
				resource.unsubscribe()
				wake_futures[0].cancel()

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Wake the current reader when the physical file changes.
	# ----------------------------------------------------------------------
	@staticmethod
	def _notify(wake_futures, _changes):
		wake_futures[0].set_result(None)

	# Make open-file writes visible to native macOS observation in batches.
	# ----------------------------------------------------------------------
	@staticmethod
	def _touch_files(paths, group):
		for path in paths:
			with suppress(FileNotFoundError):
				os.utime(path, None)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Release handles when the native namespace invalidates the carrier.
	# ----------------------------------------------------------------------
	def invalidate(self):
		with self._lock:
			for file in (self._reader, self._writer):
				if file is not None:
					file.close()

			self._reader = None
			self._writer = None

			super().invalidate()

	# Read current bytes without retaining a logical reader position.
	# ----------------------------------------------------------------------
	def read(
		self,
		position : int | None = None,  # Absolute byte offset; None starts at zero.
		length   : int | None = None   # Maximum bytes; None reads to EOF.
	) -> bytes:
		if position is None:
			position = 0

		if type(position) is int and position >= 0:
			if length is None or (type(length) is int and length >= 0):
				with self._lock:
					if self._reader is None:
						self._reader = open(self.get_path(), 'rb', buffering=0)

					self._reader.seek(position)
					result = self._reader.read() if length is None else self._reader.read(length)
			else:
				raise ValueError('length must be a non-negative integer or None')
		else:
			raise ValueError('position must be a non-negative integer or None')

		return result

	# Append and flush bytes without opening the file for every write.
	# ----------------------------------------------------------------------
	def write(
		self,
		data : bytes  # Bytes to append to the existing file.
	) -> None:
		if isinstance(data, bytes):
			if data:
				with self._lock:
					if self._writer is None:
						self._writer = open(self.get_path(), 'ab')

						if sys.platform == 'darwin':
							with Stream._metadata_lock:
								if Stream._metadata_queue is None:
									Stream._metadata_queue = ChangeQueue(Stream._touch_files)

					self._writer.write(data)
					self._writer.flush()

				if sys.platform == 'darwin':
					Stream._metadata_queue.submit([self.get_path()])
		else:
			raise TypeError('Stream data must be bytes')
