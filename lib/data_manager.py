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

	# Notify every source of subscription changes without exposing Resources.
	# ----------------------------------------------------------------------
	@classmethod
	def _broadcast(cls, operation, ids):
		for manager in DataManager.__subclasses__():
			getattr(manager(), operation)(ids)

	# Let sources start physical observation of newly requested IDs.
	# ----------------------------------------------------------------------
	def _subscribe(self, ids):
		return None

	# Let sources stop physical observation of IDs no longer needed.
	# ----------------------------------------------------------------------
	def _unsubscribe(self, ids):
		return None

	# Select changes relevant to the observed IDs, including source-specific membership.
	# ----------------------------------------------------------------------
	def _match(self, ids, changes):
		return {
			identifier: change
			for identifier, change in changes.items()
			if identifier in ids
		}

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Register a Resource and start observation of its IDs.
	# ----------------------------------------------------------------------
	@classmethod
	def subscribe(cls, resource):
		DataManager._resources.append(resource)
		cls._broadcast('_subscribe', resource.observed_ids)

	# Unregister a Resource so sources can release unused observation.
	# ----------------------------------------------------------------------
	@classmethod
	def unsubscribe(cls, resource):
		DataManager._resources.remove(resource)
		cls._broadcast('_unsubscribe', resource.observed_ids)

	# Deliver source changes to every interested Resource.
	# ----------------------------------------------------------------------
	def update(self, changes):
		for resource in tuple(DataManager._resources):
			matched = self._match(resource.observed_ids, changes)

			if matched:
				resource.update(matched)
