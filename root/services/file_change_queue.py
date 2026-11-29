# ==============================================================================
# FILE CHANGE QUEUE
# ==============================================================================
# PURPOSE:
# Coalesce native filesystem changes independently of object changes.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Filesystem event batching and delivery to FileManager.
# Delegates: Ordered coalescing to ChangeQueue and observation to FileManager.
# ==============================================================================

from almasi import a


class FileChangeQueue(a.Singleton):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Restore native event pairs for FileManager without losing change kinds.
	# ----------------------------------------------------------------------
	def _on_change(self, changes, group):
		self._receive_updates({
			(change, path)
			for path, kinds in changes.items()
			for change in kinds
		})

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Start the filesystem worker when native observation becomes necessary.
	# ----------------------------------------------------------------------
	def initialize(self):
		self._receive_updates = a.services.FileManager.receive_updates
		self._queue           = a.ChangeQueue(on_change=self._on_change)

	# Preserve conflicting kinds for the same path across native batches.
	# ----------------------------------------------------------------------
	def submit(self, changes):
		paths = {}

		for change, path in changes:
			paths.setdefault(path, set()).add(change)

		self._queue.submit(paths)
