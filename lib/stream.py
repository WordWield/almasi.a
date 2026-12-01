# ==============================================================================
# STREAM
# ==============================================================================
# PURPOSE:
# Append binary data to a named file and read independent byte ranges.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Byte-oriented append and range access.
# Delegates: Filesystem identity and subscription to File.
# ==============================================================================

from .file import File


class Stream(File):

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Read a byte range without retaining a reader position.
	# ----------------------------------------------------------------------
	def read(
		self,
		position : int | None = None,  # Absolute byte offset; None starts at zero.
		length   : int | None = None  # Maximum bytes; None reads to EOF.
	) -> bytes:
		if position is None:
			position = 0

		if type(position) is int and position >= 0:
			if length is None or (type(length) is int and length >= 0):
				with open(self.get_path(), 'rb') as file:
					file.seek(position)
					result = file.read() if length is None else file.read(length)
			else:
				raise ValueError('length must be a non-negative integer or None')
		else:
			raise ValueError('position must be a non-negative integer or None')

		return result

	# Append bytes without replacing existing history.
	# ----------------------------------------------------------------------
	def write(
		self,
		data : bytes  # Bytes to append to the existing file.
	) -> None:
		if isinstance(data, bytes):
			if data:
				with open(self.get_path(), 'ab') as file:
					file.write(data)
		else:
			raise TypeError('Stream data must be bytes')
