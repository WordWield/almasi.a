# ==============================================================================
# FILE
# ==============================================================================
# PURPOSE:
# Read current filesystem data through its format loader.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: File access and format-specific loading.
# Delegates: Namespace value caching to A and Directory.
# ==============================================================================

import os

from .filesystem_item import FilesystemItem


class File(FilesystemItem):

	# ==========================================================================
	# FRAMEWORK METHODS
	# ==========================================================================

	# Keep file-specific content state separate from shared resource identity.
	# --------------------------------------------------------------------------
	def __init__(self, lib, path, route, load_method=None, hash_method=None):
		super().__init__(lib, path, route)

		self._hash = None

		self._load_method = load_method
		self._hash_method = hash_method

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
		lib       = self.get_lib()
		directory = lib.Directory(lib, os.path.dirname(self.get_path()), self.get_route().rsplit('.', 1)[0])
		directory.save(self.get_name(), data)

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
		binary: bool = False  # Return bytes instead of UTF-8 text.
	) -> str | bytes:
		with open(self.get_path(), 'rb' if binary else 'r', **({} if binary else {'encoding': 'utf-8', 'newline': ''})) as source:
			result = source.read()

		return result

	# Replace physical content without serializing it through a plugin.
	# ----------------------------------------------------------------------
	def write(
		self,
		data: str | bytes  # Physical text or bytes to store.
	) -> None:
		lib       = self.get_lib()
		directory = lib.Directory(lib, os.path.dirname(self.get_path()), self.get_route().rsplit('.', 1)[0])
		directory.write(self.get_name(), data)
