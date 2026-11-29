# ==============================================================================
# DATA MANAGER
# ==============================================================================
# PURPOSE:
# Unify observation of all data sources through one active Resource list.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: The active Resource list and its lifecycle, change kinds and matching.
# Delegates: ID-only observation and source-specific matching to subclasses;
# observed membership and subscriber delivery to Resource.
# ==============================================================================

from .singleton import Singleton


class DataManager(Singleton):

	ADDED   = 'added'
	REMOVED = 'removed'
	CHANGED = 'changed'

	_resources = []

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Provide the current observed IDs for physical watcher management (called by subclass).
	# ----------------------------------------------------------------------
	@classmethod
	def _get_observed_ids(cls):
		return {
			identifier
			for resource in DataManager._resources
			for identifier in resource.observed_ids
		}

	# Let sources start physical observation of newly requested IDs.
	# ----------------------------------------------------------------------
	def _subscribe(self, ids):
		raise NotImplementedError

	# Let sources stop physical observation of IDs no longer needed.
	# ----------------------------------------------------------------------
	def _unsubscribe(self, ids):
		raise NotImplementedError

	# Match native source events to observed IDs and return the Resource changes dict.
	# ----------------------------------------------------------------------
	def _match(self, ids, changes):
		raise NotImplementedError

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Register a Resource and start observation of its IDs.
	# ----------------------------------------------------------------------
	@classmethod
	def subscribe(cls, resource):
		DataManager._resources.append(resource)
		for manager in DataManager.__subclasses__():
			manager()._subscribe(resource.observed_ids)

	# Unregister a Resource so sources can release unused observation.
	# ----------------------------------------------------------------------
	@classmethod
	def unsubscribe(cls, resource):
		DataManager._resources.remove(resource)
		unused_ids = resource.observed_ids.copy()

		for other in DataManager._resources:
			unused_ids.difference_update(other.observed_ids)

		if unused_ids:
			for manager in DataManager.__subclasses__():
				manager()._unsubscribe(unused_ids)

	# Deliver native source changes to every interested Resource.
	# ----------------------------------------------------------------------
	def receive_updates(
		self,
		changes  # Native source event batch; _match() returns the Resource changes dict.
	):
		for resource in tuple(DataManager._resources):
			matched = self._match(resource.observed_ids, changes)

			if matched:
				resource.receive_updates(matched)
