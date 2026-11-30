# ==============================================================================
# FILE CHANGE QUEUE
# ==============================================================================
# PURPOSE:
# Coalesce file read identities before updating their originating read scopes.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Delivery of file ID batches to the supplied scope receivers.
# Delegates: Queueing, coalescing and completion to ChangeQueue; scope identity
# and Resource publication to Tracker.
# ==============================================================================

from almasi import a


class FileChangeQueue(a.Singleton):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Deliver the merged identities to the scopes selected by the producer.
	# ----------------------------------------------------------------------
	@staticmethod
	def _on_change(changes, group):
		for update in group:
			update(changes)

	_queue = a.ChangeQueue(_on_change.__func__)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Submit file IDs and the immutable tuple of originating set receivers.
	# ----------------------------------------------------------------------
	def submit(self, changes, group):
		self._queue.submit(changes, group)

	# Complete preceding file submissions before a scope publishes its IDs.
	# ----------------------------------------------------------------------
	def flush(self):
		self._queue.flush()
