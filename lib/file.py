# ==============================================================================
# FILE
# ==============================================================================
# PURPOSE:
# Provide direct access to file bytes and to the objects they represent.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Physical reads, appends and independent readers of one file.
# Delegates: Replacement and namespace invalidation to Directory, physical
# observation to Resource.
# ==============================================================================

import asyncio
import os
import sys

from collections.abc import AsyncIterator
from contextlib      import nullcontext, suppress
from functools       import partial
from threading       import Lock

from .change_queue    import ChangeQueue
from .filesystem_item import FilesystemItem


class File(FilesystemItem):

	_CHUNK_SIZE   = 65536    # Maximum bytes per live read.
	_READ_TIMEOUT = 1        # Recheck when physical observation misses a write.
	_ENCODING     = 'utf-8'  # Encoding of physical text.

	_metadata_queue = None    # Batched macOS updates for open-file writes.
	_metadata_lock  = Lock()  # Serialize creation of the shared metadata queue.

	_reader      = None  # Retained binary range reader.
	_writer      = None  # Retained binary append writer.
	_lock        = None  # Protect retained handles from concurrent use or invalidation.
	_hash        = None  # Cached physical hash.
	_load_method = None  # Bound semantic loader.
	_hash_method = None  # Bound hash calculation.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Bind the format loader and hash operation to this file.
	# --------------------------------------------------------------------------
	def __init__(
		self,
		lib,                 # Library supplying the physical file.
		path,                # Canonical physical path.
		route,               # Logical namespace route.
		load_method = None,  # Bound format loader.
		hash_method = None   # Bound physical hash calculation.
	):
		super().__init__(lib, path, route)

		self._lock        = Lock()
		self._hash        = None
		self._load_method = load_method
		self._hash_method = hash_method

	# Follow one physical file from its beginning independently of other readers.
	# ----------------------------------------------------------------------
	async def __aiter__(self) -> AsyncIterator[bytes]:
		loop  = asyncio.get_running_loop()
		ready = asyncio.Event()

		with open(self.get_path(), 'rb') as source:
			resource = self.subscribe(partial(self._notify, loop, ready))

			try:
				while True:
					ready.clear()
					data = source.read(self._CHUNK_SIZE)

					if data:
						yield data
					else:
						timer = loop.call_later(self._READ_TIMEOUT, ready.set)

						try:
							await ready.wait()
						finally:
							timer.cancel()
			finally:
				resource.unsubscribe()

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Coalesce native change notifications on the reader's own event loop.
	# ----------------------------------------------------------------------
	@staticmethod
	def _notify(loop, ready, _changes):
		loop.call_soon_threadsafe(ready.set)

	# Make open-file writes visible to native macOS observation in batches.
	# ----------------------------------------------------------------------
	@staticmethod
	def _touch_files(paths, group):
		for path in paths:
			with suppress(FileNotFoundError):
				os.utime(path, None)

	# Route mutations through the directory that owns the physical file.
	# ----------------------------------------------------------------------
	def _parent_directory(self):
		lib = self.get_lib()
		return lib.Directory(lib, os.path.dirname(self.get_path()), self.get_route().rsplit('.', 1)[0])

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Release retained handles and hash state after native invalidation.
	# ----------------------------------------------------------------------
	def invalidate(self):
		with self._lock:
			for handle in (self._reader, self._writer):
				if handle is not None:
					handle.close()

			self._reader = None
			self._writer = None
			self._hash   = None

	# Preserve the established public carrier-type predicate.
	# ----------------------------------------------------------------------
	def is_directory(self):
		return False

	# Replace ordinary file content through its native format owner.
	# ----------------------------------------------------------------------
	def save(
		self,
		data  # Value accepted by the file's format plugin.
	) -> None:
		self._parent_directory().save(self.get_name(), data)

	# Obtain the interpreted object through the file's format loader.
	# ----------------------------------------------------------------------
	def load(self):
		if self._load_method is not None:
			result = self._load_method()
			owner  = result if isinstance(result, type) else type(result)

			if hasattr(owner, '__on_load__'):
				loaded = owner.__on_load__(self)
				if loaded is not None:
					result = loaded
		else:
			result = None

		return result

	# Read physical text or bytes, optionally within an independent range.
	# ----------------------------------------------------------------------
	def read(
		self,
		binary   : bool       = False,  # Return bytes instead of UTF-8 text.
		position : int | None = None,   # Absolute offset; text must start at a character boundary.
		length   : int | None = None    # Maximum bytes or text characters.
	) -> str | bytes:
		is_position = position is None or (type(position) is int and position >= 0)
		is_length   = length is None or (type(length) is int and length >= 0)

		if is_position and is_length:
			is_range = binary and (position is not None or length is not None)

			with self._lock if is_range else nullcontext():
				if is_range:
					if self._reader is None:
						self._reader = open(self.get_path(), 'rb', buffering=0)

					context = nullcontext(self._reader)
				else:
					context = open(
						self.get_path(), 'rb' if binary else 'r',
						encoding=None if binary else self._ENCODING, newline=None if binary else ''
					)

				with context as source:
					if is_range or position is not None:
						source.seek(position if position is not None else 0)

					result = source.read() if length is None else source.read(length)
		else:
			raise ValueError('position and length must be non-negative integers or None')

		return result

	# Replace or append physical text or bytes without format serialization.
	# ----------------------------------------------------------------------
	def write(
		self,
		data   : str | bytes,         # Physical content to store.
		append : bool        = False  # Append rather than replace the content.
	) -> None:
		if isinstance(data, (str, bytes)):
			if append:
				if data:
					with self._lock:
						if self._writer is None:
							if not os.path.islink(self.get_path()):
								self._writer = open(self.get_path(), 'ab')
							else:
								raise ValueError('Symbolic link is not allowed')

							if sys.platform == 'darwin':
								with File._metadata_lock:
									if File._metadata_queue is None:
										File._metadata_queue = ChangeQueue(File._touch_files)

						self._writer.write(data.encode(self._ENCODING) if isinstance(data, str) else data)
						self._writer.flush()
						self._hash = None

					if sys.platform == 'darwin':
						File._metadata_queue.submit([self.get_path()])

					if self._load_method is not None:
						self._parent_directory().invalidate(self.get_name())
			else:
				self._parent_directory().write(self.get_name(), data)
		else:
			raise TypeError('File content must be str or bytes')
