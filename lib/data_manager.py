# ==============================================================================
# DATA MANAGER
# ==============================================================================
# PURPOSE:
# Files and O use different storage but their IDs share one identity space.
# Every source can therefore find the interested Resources in the same list,
# without a separate registration or dependency index for each source.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: The shared active Resource list, change kinds and common matching.
# Delegates: Source observation lifetime and source-specific matching to
# subclasses; membership and subscriber delivery to Resource.
# ==============================================================================

from .singleton import Singleton


class DataManager(Singleton):

	ADDED   = 'added'
	REMOVED = 'removed'
	CHANGED = 'changed'

	resources = []

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# The base announces observation to the sources; inherited operations on
	# a source do nothing unless that source actually needs to manage watchers.
	# ----------------------------------------------------------------------
	@classmethod
	def _broadcast(cls, operation, ids):
		if cls is DataManager:
			managers = cls.__subclasses__()
			seen     = set()

			for manager in managers:
				if manager not in seen:
					seen.add(manager)
					managers.extend(manager.__subclasses__())
					getattr(manager(), operation)(ids)

	# Identity alone is sufficient for O; a filesystem source may also admit
	# new members of an observed directory or expand a directory removal.
	# ----------------------------------------------------------------------
	def _match(self, resource, changes):
		return {
			identifier: change
			for identifier, change in changes.items()
			if identifier in resource.observed_ids
		}

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Send all IDs, not a global delta: only the filesystem needs to decide
	# which physical observations to start.
	# ----------------------------------------------------------------------
	@classmethod
	def subscribe(cls, ids):
		cls._broadcast('subscribe', ids)

	# Let each source consult the current active Resources before releasing
	# observation; another Resource may still need the same data.
	# ----------------------------------------------------------------------
	@classmethod
	def unsubscribe(cls, ids):
		cls._broadcast('unsubscribe', ids)

	# Each source uses the same active list and the Resource's own ID set.
	# A callback may unsubscribe a Resource during delivery.
	# ----------------------------------------------------------------------
	def update(self, changes):
		for resource in tuple(DataManager.resources):
			if resource in DataManager.resources:
				matched = self._match(resource, changes)

				if matched:
					resource.update(matched)
