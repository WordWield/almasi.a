# ==============================================================================
# RESOURCE
# ==============================================================================
# PURPOSE:
# Observe a set of data identities independently of their storage.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Committed and provisional membership and membership-change signals.
# Delegates: Physical observation and delivery to external consumers.
# ==============================================================================

from contextlib import contextmanager

from .module import Module


class Resource(Module):

	ADDED   = 'added'    # Identity admitted to observation.
	REMOVED = 'removed'  # Identity removed from observation.
	CHANGED = 'changed'  # Existing identity changed.

	_committed_ids  = None  # Authoritative membership used by observers.
	_collecting_ids = None  # Provisional membership during tracking.
	callback        = None  # Listener of committed membership changes.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Create an independent description of observed identities.
	# ----------------------------------------------------------------------
	def __init__(
		self,
		observed_ids = None  # Initial identities, empty by default.
	):
		self._committed_ids = frozenset() if observed_ids is None else frozenset(observed_ids)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Expose the live collection inside tracking and committed IDs otherwise.
	# ----------------------------------------------------------------------
	@property
	def observed_ids(self):
		return self._committed_ids if self._collecting_ids is None else self._collecting_ids

	# Expose only the membership that physical observers may act upon.
	# ----------------------------------------------------------------------
	@property
	def committed_ids(self):
		return self._committed_ids

	# Report whether native updates must be suppressed during tracking.
	# ----------------------------------------------------------------------
	@property
	def is_paused(self):
		return self._collecting_ids is not None

	# Publish discovered IDs only after a successful collection.
	# ----------------------------------------------------------------------
	@contextmanager
	def collect_ids(
		self,
		ids  # Mutable collection populated by the tracking computation.
	):
		previous = self._collecting_ids
		self._collecting_ids = ids
		try:
			yield
			if previous is None:
				self.update_ids(ids)
		finally:
			self._collecting_ids = previous

	# Replace committed membership and signal its transition.
	# ----------------------------------------------------------------------
	def update_ids(
		self,
		ids,                 # Complete replacement membership.
		replacement = True   # Whether this is an explicit dependency replacement.
	):
		ids = frozenset(ids)
		if ids != self._committed_ids:
			previous_ids        = self._committed_ids
			self._committed_ids = ids

			if self.callback is not None:
				self.callback(self, previous_ids, replacement)

	# Apply native membership changes unless tracking suppresses them.
	# ----------------------------------------------------------------------
	def receive_updates(
		self,
		changes  # Canonical change mapping for this Resource.
	):
		accepted = not self.is_paused
		if accepted:
			added   = {identifier for identifier, change in changes.items() if change == self.ADDED}
			removed = {identifier for identifier, change in changes.items() if change == self.REMOVED}

			self.update_ids((self._committed_ids | added) - removed, replacement=False)

		return accepted
