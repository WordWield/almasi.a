# ==============================================================================
# RESOURCE
# ==============================================================================
# PURPOSE:
# Observe a set of data identities independently of their storage.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: One observed ID set, one callback and the lifetime of the observation.
# Delegates: Active-list registration, matching and physical observation to
# DataManager; reading and writing data to their natural owners.
# ==============================================================================

from .data_manager import DataManager
from .module       import Module


class Resource(Module):

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Create an observation without starting it before a subscriber exists.
	# ----------------------------------------------------------------------
	def __init__(self, observed_ids=None):
		self.observed_ids = set() if observed_ids is None else set(observed_ids)
		self.callback     = None

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Start observation and deliver the initial ID set to one subscriber.
	# ----------------------------------------------------------------------
	def subscribe(self, callback):
		if callable(callback):
			if self.callback is None:
				self.callback = callback
				DataManager.subscribe(self)
			else:
				raise RuntimeError('Resource already has a subscriber')
		else:
			raise TypeError('Resource callback must be callable')

	# End observation and release the subscriber and its registration.
	# ----------------------------------------------------------------------
	def unsubscribe(self, ids_before_removal=None):
		if self.callback is not None:
			self.callback = None
			DataManager.unsubscribe(self, ids_before_removal)

	# Maintain observed membership and deliver relevant changes to the subscriber.
	# ----------------------------------------------------------------------
	def receive_updates(
		self,
		changes  # dict[str | int, str]: ID -> 'added' | 'removed' | 'changed'
	):
		callback = self.callback

		if callback is not None:
			added   = {identifier for identifier, change in changes.items() if change == DataManager.ADDED}
			removed = {identifier for identifier, change in changes.items() if change == DataManager.REMOVED}

			ids_before_removal = self.observed_ids

			if added or removed:
				self.observed_ids = (self.observed_ids | added) - removed

			callback(changes)

			if not self.observed_ids:
				self.unsubscribe(ids_before_removal)
