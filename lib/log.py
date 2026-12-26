# ==============================================================================
# LOG
# ==============================================================================
# PURPOSE:
# Store timestamped text records in a self-contained append-only file.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Record filtering, timestamp selection and reversible line encoding.
# Delegates: Text storage, identity and subscription to File.
# ==============================================================================

import json
from math   import isfinite
from time   import time
from typing import Callable

from .file import File


class Log(File):

	filter: Callable[[str], str] | None = None  # Transform records before storage.

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Return complete records at or after the supplied timestamp.
	# ----------------------------------------------------------------------
	def read(
		self,
		position : float | None = None  # Inclusive Unix timestamp; None reads all.
	) -> list[tuple[float, str]]:
		if position is None or (type(position) in (int, float) and isfinite(position)):
			result = []

			try:
				data = super().read()
			except UnicodeDecodeError as error:
				end = error.object.rfind(b'\n') + 1

				if error.start >= end:
					data = error.object[:end].decode(error.encoding)
				else:
					raise

			for line in data.split('\n')[:-1]:
				timestamp, text = line.split('\t', 1)
				timestamp       = float(timestamp)

				if position is None or timestamp >= position:
					result.append((timestamp, json.loads(text)))
		else:
			raise ValueError('position must be a finite Unix timestamp or None')

		return result

	# Append one timestamped record, escaping embedded line separators.
	# ----------------------------------------------------------------------
	def write(
		self,
		data : str  # Original text, including any embedded newlines.
	) -> None:
		if isinstance(data, str):
			if self.filter is not None:
				data = self.filter(data)

			if isinstance(data, str):
				record = f'{time()}\t{json.dumps(data, ensure_ascii=False)}\n'
				super().write(record, append=True)
			else:
				raise TypeError('Log filter must return a string')
		else:
			raise TypeError('Log data must be a string')
