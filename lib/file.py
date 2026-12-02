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
import sys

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
	def write(
		self,
		data  # Value accepted by the file's format plugin.
	) -> None:
		lib       = self.get_lib()
		directory = lib.Directory(lib, os.path.dirname(self.get_path()), self.get_route().rsplit('.', 1)[0])
		directory.write(self.get_name(), data)

	# Invoke the format loader for every explicit read.
	# ----------------------------------------------------------------------
	def read(self):
		if self._load_method is not None:
			result = self._load_method()
			owner  = result if isinstance(result, type) else type(result)

			if hasattr(owner, '__on_load__'):
				module = sys.modules.get(owner.__module__)
				owner.__on_load__(self)

				if isinstance(result, type) and sys.modules.get(owner.__module__) is not module:
					result = self._load_method()
		else:
			result = None

		return result

