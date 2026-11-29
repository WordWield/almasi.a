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

from .filesystem_item import FilesystemItem


class File(FilesystemItem):

	__is_code__      = False
	__record_reads__ = None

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

	# Record data reads without treating executable component access as data.
	# ----------------------------------------------------------------------
	def __record_read__(self):
		record = File.__record_reads__

		if record is not None and not self.__is_code__:
			record(self.get_path())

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

	# Invoke the format loader for every explicit read.
	# ----------------------------------------------------------------------
	def load(self):
		self.__record_read__()

		if self._load_method is not None:
			result = self._load_method()
			owner  = result if isinstance(result, type) else type(result)

			if hasattr(owner, '__on_load__'):
				owner.__on_load__(self)
		else:
			result = None

		return result

	# Read the file through its format loader.
	# ----------------------------------------------------------------------
	def read(self):
		return self.load()
