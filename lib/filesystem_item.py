# ==============================================================================
# FILESYSTEM ITEM
# ==============================================================================
# PURPOSE:
# Represent a filesystem carrier in its effective library namespace.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Carrier identity in its supplying and effective namespaces.
# Delegates: Reading to concrete carriers and observation to Resource.
# ==============================================================================

import os

from .module   import Module
from .resource import Resource


class FilesystemItem(Module):

	# ==========================================================================
	# FRAMEWORK METHODS
	# ==========================================================================

	# Keep source ownership distinct from the namespace through which it is seen.
	# --------------------------------------------------------------------------
	def __init__(self, lib, path, route):
		self.__lib__         = lib
		self.__path__        = os.path.realpath(path)
		self.__route__       = route
		self._namespace_lib  = lib

	# Describe the carrier without realizing its content.
	# --------------------------------------------------------------------------
	def __repr__(self):
		return f'<{type(self).__name__} `{self.get_route()}` path=`{self.get_path()}`>'

	# ==========================================================================
	# PUBLIC METHODS
	# ==========================================================================

	# Observe the carrier and its discoverable descendants.
	# ----------------------------------------------------------------------
	def subscribe(self, callback):
		ids = [self.get_path()]

		if self.is_directory():
			ids.extend(item.get_path() for item in self.list(recursive=True))

		resource = Resource(ids)
		resource.subscribe(callback)

		return resource

	# Return the namespace in which this carrier is observed.
	# ----------------------------------------------------------------------
	def get_namespace(self):
		return self._namespace_lib

	# Return the canonical physical path.
	# --------------------------------------------------------------------------
	def get_path(self):
		return self.__path__

	# Return the logical route in the Almasi namespace.
	# --------------------------------------------------------------------------
	def get_route(self):
		return self.__route__

	# Return the library that supplied this filesystem carrier.
	# --------------------------------------------------------------------------
	def get_lib(self):
		return self.__lib__

	# Return the physical filename or directory name.
	# --------------------------------------------------------------------------
	def get_name(self):
		return os.path.basename(self.__path__)

	# Return the physical basename without its final extension.
	# --------------------------------------------------------------------------
	def get_stem(self):
		return os.path.splitext(self.get_name())[0]

	# Return the final filename extension, including its leading dot.
	# --------------------------------------------------------------------------
	def get_extension(self):
		return os.path.splitext(self.get_name())[1]
