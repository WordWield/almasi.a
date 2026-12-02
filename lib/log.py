# ==============================================================================
# LOG
# ==============================================================================
# PURPOSE:
# Store timestamped text records in a self-contained append-only file.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Timestamp selection and reversible line encoding.
# Delegates: Byte storage, identity and subscription to Stream.
# ==============================================================================

import json
from math import isfinite
from time import time

from .stream import Stream


class Log(Stream):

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

			for line in super().read().split(b'\n')[:-1]:
				timestamp, text = line.split(b'\t', 1)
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
			record = f'{time()}\t{json.dumps(data, ensure_ascii=False)}\n'
			super().write(record.encode('utf-8'))
		else:
			raise TypeError('Log data must be a string')
