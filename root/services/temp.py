# ==============================================================================
# TEMP
# ==============================================================================
# PURPOSE:
# Measure the cost of recording namespace reads in a temporary experiment.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Collected path strings.
# Delegates: Read interception to namespace owners.
# ==============================================================================

from almasi import a


class Temp(a.Singleton):

	paths = []

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Append one observed path without additional processing.
	# ----------------------------------------------------------------------
	def submit(self, path):
		self.paths.append(path)
