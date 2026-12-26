# ==============================================================================
# STREAMS PLUGIN
# ==============================================================================
# PURPOSE:
# Resolve append-oriented file formats to their native file carriers.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Format selection for .stream and .log files.
# Delegates: Storage, reading and writing to the resolved file class.
# ==============================================================================

import os

from almasi import a


class Streams(a.Plugin):

	EXTENSIONS = ('stream', 'log')

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Resolve a file using the existing native plugin contract.
	# ----------------------------------------------------------------------
	def __call__(
		self,
		name,          # Exact filename or namespace name.
		parent_path,   # Physical directory of the candidate.
		parent_route,  # Logical directory route.
		source_lib     # Library supplying the file.
	):
		result = None
		bases  = [name] if os.path.splitext(name)[1] else [name, self.lib.String.camel_to_snake(name)]

		for base in bases:
			names = [base] if os.path.splitext(base)[1] else [f'{base}.{ext}' for ext in self.EXTENSIONS]

			for candidate in names:
				path = os.path.join(parent_path, candidate)
				ext  = os.path.splitext(candidate)[1].lstrip('.')

				if ext in self.EXTENSIONS and os.path.isfile(path):
					carrier = self.lib.Log if ext == 'log' else self.lib.File
					result  = carrier(source_lib, path, f'{parent_route}.{name}')
					break

			if result is not None:
				break

		return result
