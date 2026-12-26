# ==============================================================================
# RESOURCE
# ==============================================================================
# PURPOSE:
# Observe a set of data identities independently of their storage.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Observed identity membership and membership-change signals.
# Delegates: Physical observation and delivery to external consumers.
# ==============================================================================

from .module import Module


class Resource(Module):

	ADDED   = 'added'    # Identity admitted to observation.
	REMOVED = 'removed'  # Identity removed from observation.
	CHANGED = 'changed'  # Existing identity changed.

	_observed_ids = None  # Authoritative membership used by observers.
	callback      = None  # Listener of committed membership changes.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Create an independent description of observed identities.
	# ----------------------------------------------------------------------
	def __init__(
		self,
		observed_ids = None  # Initial identities, empty by default.
	):
		self._observed_ids = frozenset() if observed_ids is None else frozenset(observed_ids)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Expose the authoritative identity set independently of tracking.
	# ----------------------------------------------------------------------
	@property
	def observed_ids(self):
		return self._observed_ids

	# Replace committed membership and signal its transition.
	# ----------------------------------------------------------------------
	def update_ids(
		self,
		ids,                 # Complete replacement membership.
		replacement = True   # Whether this is an explicit dependency replacement.
	):
		ids = frozenset(ids)
		if ids != self._observed_ids:
			previous_ids        = self._observed_ids
			self._observed_ids = ids

			if self.callback is not None:
				self.callback(self, previous_ids, replacement)

	# Apply native membership changes to the committed dependencies.
	# ----------------------------------------------------------------------
	def receive_updates(
		self,
		changes  # Canonical change mapping for this Resource.
	) -> None:
		added   = {identifier for identifier, change in changes.items() if change == self.ADDED}
		removed = {identifier for identifier, change in changes.items() if change == self.REMOVED}

		self.update_ids((self._observed_ids | added) - removed, replacement=False)
