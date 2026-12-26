# ==============================================================================
# FILE
# ==============================================================================
# PURPOSE:
# Provide direct access to file bytes and to the objects they represent.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Physical reads, writes and the format loader bound to this carrier.
# Delegates: Namespace invalidation to Directory.
# ==============================================================================

import os

from .filesystem_item import FilesystemItem


class File(FilesystemItem):

	_ENCODING = 'utf-8'  # Encoding for physical text.

	_hash        = None  # Cached physical hash.
	_load_method = None  # Bound format loader.
	_hash_method = None  # Bound hash calculation.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Bind the format loader and hash operation to this file.
	# --------------------------------------------------------------------------
	def __init__(
		self,
		lib,                 # Library supplying this file.
		path,                # Physical path of the file.
		route,               # Logical namespace route.
		load_method = None,  # Bound format loader.
		hash_method = None   # Bound hash calculation.
	):
		super().__init__(lib, path, route)

		self._hash        = None
		self._load_method = load_method
		self._hash_method = hash_method

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Route mutations through the directory that owns the physical file.
	# ----------------------------------------------------------------------
	def _parent_directory(self):
		lib = self.get_lib()
		return lib.Directory(lib, os.path.dirname(self.get_path()), self.get_route().rsplit('.', 1)[0])

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Clear retained hash state after a successful filesystem mutation.
	# ----------------------------------------------------------------------
	def invalidate(self):
		self._hash = None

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

	# Return the physical file content without invoking its format loader.
	# ----------------------------------------------------------------------
	def read(
		self,
		binary   : bool       = False,  # Return bytes instead of UTF-8 text.
		position : int | None = None,   # Absolute offset at a valid character boundary for text.
		length   : int | None = None    # Maximum bytes or text characters.
	) -> str | bytes:
		is_position = position is None or (type(position) is int and position >= 0)
		is_length   = length is None or (type(length) is int and length >= 0)

		if is_position and is_length:
			with open(
				self.get_path(), 'rb' if binary else 'r',
				encoding = None if binary else self._ENCODING,
				newline  = None if binary else ''
			) as source:
				if position is not None:
					source.seek(position)

				result = source.read() if length is None else source.read(length)
		else:
			raise ValueError('position and length must be non-negative integers or None')

		return result

	# Write physical content at a selected byte offset or at EOF.
	# ----------------------------------------------------------------------
	def write(
		self,
		data     : str | bytes,         # Physical content matching binary mode.
		binary   : bool       = False,  # Write bytes instead of UTF-8 text.
		position : int | None = 0,      # Absolute byte offset; None means EOF.
		truncate : bool       = True    # Remove the suffix after writing.
	) -> None:
		if isinstance(data, bytes if binary else str):
			if position is None or (type(position) is int and position >= 0):
				if position is not None or data:
					directory = self._parent_directory()
					name      = self.get_name()
					path      = directory.join(name)

					if not os.path.islink(path):
						if position is None:
							mode = 'a'
						elif (position == 0 and truncate) or not os.path.exists(path):
							mode = 'w'
						else:
							mode = 'r+'

						try:
							with open(
								path, mode + 'b' if binary else mode,
								encoding = None if binary else self._ENCODING,
								newline  = None if binary else ''
							) as target:
								if position is not None:
									target.seek(position)

								target.write(data)

								if position is not None and truncate:
									target.truncate()
						finally:
							self.invalidate()
							directory.invalidate(name)
					else:
						raise ValueError(f'Symbolic link is not allowed: {path}')
			else:
				raise ValueError('position must be a non-negative integer or None')
		else:
			raise TypeError('File content must match binary mode')

	# Append physical content through the same write operation.
	# ----------------------------------------------------------------------
	def append(
		self,
		data   : str | bytes,        # Physical content matching binary mode.
		binary : bool        = False  # Append bytes instead of UTF-8 text.
	) -> None:
		File.write(self, data, binary=binary, position=None, truncate=False)
