# ==============================================================================
# FILE
# ==============================================================================
# PURPOSE:
# Provide direct access to file bytes and to the objects they represent.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Physical reads, appends and the format loader bound to this carrier.
# Delegates: Replacement and namespace invalidation to Directory.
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

	# Replace physical content without serializing it through a plugin.
	# ----------------------------------------------------------------------
	def write(
		self,
		data: str | bytes  # Physical text or bytes to store.
	) -> None:
		self._parent_directory().write(self.get_name(), data)

	# Append physical content without replacing existing bytes.
	# ----------------------------------------------------------------------
	def append(
		self,
		data : str | bytes  # Text or bytes to append.
	) -> None:
		if isinstance(data, (str, bytes)):
			if data:
				directory = self._parent_directory()
				name      = self.get_name()
				path      = directory.join(name)
				binary    = isinstance(data, bytes)

				if not os.path.islink(path):
					try:
						with open(
							path, 'ab' if binary else 'a',
							encoding = None if binary else self._ENCODING,
							newline  = None if binary else ''
						) as target:
							target.write(data)
					finally:
						self.invalidate()
						directory.invalidate(name)
				else:
					raise ValueError(f'Symbolic link is not allowed: {path}')
		else:
			raise TypeError('File content must be str or bytes')
