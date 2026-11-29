# ==============================================================================
# TRACKER
# ==============================================================================
# PURPOSE:
# Discover Resource dependencies from data accesses within an execution scope.
#
# RESPONSIBILITY BOUNDARIES:
# Intended ownership: Read/write scope isolation and publication of IDs.
# The recording and replacement contracts await owner approval.
# Delegates: Access interception and committed-write reporting to the sources;
# observation lifetime and membership to Resource.
# ==============================================================================

from almasi import a


class Tracker(a.Singleton):

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Discover the IDs read by a computation as Resource dependencies.
	# ----------------------------------------------------------------------
	def track_reads(self, resource=None):
		raise NotImplementedError('Read tracking API is pending owner approval')

	# Discover surviving locally written IDs as Resource dependencies.
	# ----------------------------------------------------------------------
	def track_writes(self, resource=None):
		raise NotImplementedError('Write tracking API is pending owner approval')

