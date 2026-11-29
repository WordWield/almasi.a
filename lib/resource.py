# ==============================================================================
# RESOURCE
# ==============================================================================
# PURPOSE:
# Observation is independent of the data being observed. One Resource may
# follow files, directories and O entities together, using their unique IDs.
# The subscriber wants changes, not knowledge of the underlying data source.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: One observed ID set, one callback and the lifetime of the observation.
# Delegates: Matching incoming source events and physical observation to
# DataManager; reading and writing data to their natural owners.
# ==============================================================================

from .data_manager import DataManager
from .module       import Module


class Resource(Module):

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Collecting dependencies must not start a watcher before a consumer
	# actually needs to observe them.
	# ----------------------------------------------------------------------
	def __init__(self, observed_ids=None):
		self.observed_ids = set() if observed_ids is None else set(observed_ids)
		self.callback     = None

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# A Resource has one consumer; any client fan-out belongs to that consumer.
	# The initial ADDED events describe the current set, not new source data.
	# ----------------------------------------------------------------------
	def subscribe(self, callback):
		if callable(callback):
			if self.callback is None:
				if self.observed_ids:
					self.callback = callback
					DataManager.resources.append(self)
					DataManager.subscribe(self.observed_ids)
					callback({
						identifier: DataManager.ADDED
						for identifier in self.observed_ids
					})
			else:
				raise RuntimeError('Resource already has a subscriber')
		else:
			raise TypeError('Resource callback must be callable')

	# Release this observation before asking sources to stop watching so they
	# can see whether another active Resource still needs those IDs.
	# ----------------------------------------------------------------------
	def unsubscribe(self):
		if self.callback is not None:
			self.callback = None
			DataManager.resources.remove(self)
			DataManager.unsubscribe(self.observed_ids)

	# A new computation replaces the entire dependency set of the same
	# Resource. Sources receive the full sets; only they know whether a
	# comparison is necessary. An empty set ends the observation.
	# ----------------------------------------------------------------------
	def replace(self, ids):
		previous          = self.observed_ids
		self.observed_ids = set(ids)

		if self.callback is not None:
			if not self.observed_ids:
				self.callback = None
				DataManager.resources.remove(self)

			DataManager.unsubscribe(previous)

			if self.observed_ids:
				DataManager.subscribe(self.observed_ids)

	# Membership belongs here, not in each DataManager. CHANGED leaves it
	# intact. Keep the callback long enough to deliver even the last removal.
	# ----------------------------------------------------------------------
	def update(self, changes):
		callback = self.callback

		if callback is not None:
			added   = {identifier for identifier, change in changes.items() if change == DataManager.ADDED}
			removed = {identifier for identifier, change in changes.items() if change == DataManager.REMOVED}

			if added or removed:
				self.replace((self.observed_ids | added) - removed)

			callback(changes)
