# ==============================================================================
# TRACKER
# ==============================================================================
# PURPOSE:
# A computation discovers the data it depends on by reading or writing it.
# File and O access have different interception points but both discover IDs.
# Collect those IDs once, in the caller's scope, and replace the Resource's
# dependencies without replacing its identity or restarting its subscriber.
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

	# A read computation can discover a different set of dependencies every
	# time without creating another observation or losing its subscriber.
	# ----------------------------------------------------------------------
	def track_reads(self, resource=None):
		raise NotImplementedError('Read tracking API is pending owner approval')

	# A successful write scope observes surviving data, not an operation log.
	# Sources must report committed local writes in the caller's context.
	# ----------------------------------------------------------------------
	def track_writes(self, resource=None):
		raise NotImplementedError('Write tracking API is pending owner approval')

