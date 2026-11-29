# ==============================================================================
# DATA MANAGER
# ==============================================================================
# PURPOSE:
# Files and O use different storage but their IDs share one identity space.
# Every source can therefore find the interested Resources in the same list,
# without a separate registration or dependency index for each source.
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

	# Sources receive only IDs; the base alone knows which Resources exist.
	# ----------------------------------------------------------------------
	@classmethod
	def _broadcast(cls, operation, ids):
		for manager in DataManager.__subclasses__():
			getattr(manager(), operation)(ids)

	# O already observes its data; only sources needing physical observation
	# have to override these operations.
	# ----------------------------------------------------------------------
	def _subscribe(self, ids):
		return None

	# A source may release physical observation without knowing which
	# Resource ended it.
	# ----------------------------------------------------------------------
	def _unsubscribe(self, ids):
		return None

	# Identity alone is sufficient for O; a filesystem source may also admit
	# new members of an observed directory or expand a directory removal.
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

	# The base owns registration; sources receive the complete ID set, not
	# the Resource or a globally deduplicated delta.
	# ----------------------------------------------------------------------
	@classmethod
	def subscribe(cls, resource):
		DataManager._resources.append(resource)
		cls._broadcast('_subscribe', resource.observed_ids)

	# Remove the Resource before notifying sources so they can see which
	# identities are still needed by other active observations.
	# ----------------------------------------------------------------------
	@classmethod
	def unsubscribe(cls, resource):
		DataManager._resources.remove(resource)
		cls._broadcast('_unsubscribe', resource.observed_ids)

	# A Resource has already replaced its IDs. Keep its position in the
	# active list unless it is empty, and let sources reconcile full sets.
	# ----------------------------------------------------------------------
	@classmethod
	def replace(cls, resource, previous_ids):
		if not resource.observed_ids:
			DataManager._resources.remove(resource)

		cls._broadcast('_unsubscribe', previous_ids)

		if resource.observed_ids:
			cls._broadcast('_subscribe', resource.observed_ids)

	# Filesystem needs to know which data is still observed, not by whom.
	# Derive the union when needed instead of maintaining another set.
	# ----------------------------------------------------------------------
	@classmethod
	def get_observed_ids(cls):
		return {
			identifier
			for resource in DataManager._resources
			for identifier in resource.observed_ids
		}

	# Each source uses the same active list and the Resource's own ID set.
	# A callback may unsubscribe a Resource during delivery.
	# ----------------------------------------------------------------------
	def update(self, changes):
		for resource in tuple(DataManager._resources):
			matched = self._match(resource.observed_ids, changes)

			if matched:
				resource.update(matched)
