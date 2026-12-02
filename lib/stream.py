# ==============================================================================
# STREAM
# ==============================================================================
# PURPOSE:
# Append binary data to a named file and read independent byte ranges.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Byte-oriented append, range access and retained file descriptors.
# Delegates: Filesystem identity and subscription to File.
# ==============================================================================

import os
import sys
from contextlib import suppress
from threading  import Lock

from .change_queue import ChangeQueue
from .file         import File


class Stream(File):

	_metadata_queue = None
	_metadata_lock  = Lock()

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

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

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
