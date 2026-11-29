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

	# Let sources start physical observation of newly requested IDs.
	# ----------------------------------------------------------------------
	def _subscribe(self, ids):
		raise NotImplementedError

	# Let sources stop physical observation of IDs no longer needed.
	# ----------------------------------------------------------------------
	def _unsubscribe(self, ids):
		raise NotImplementedError

	# Select changes relevant to the observed IDs, including source-specific membership.
	# ----------------------------------------------------------------------
	def _match(self, ids, changes):
		raise NotImplementedError

	# Release the active reference and let sources stop unused observation.
	# ----------------------------------------------------------------------
	@classmethod
	def _release(cls, resource, ids):
		DataManager._resources.remove(resource)
		resource.callback = None
		for manager in DataManager.__subclasses__():
			manager()._unsubscribe(ids)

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
		DataManager._release(resource, resource.observed_ids)

	# Deliver normalized source changes to every interested Resource.
	# ----------------------------------------------------------------------
	def update(self, changes):
		for resource in tuple(DataManager._resources):
			matched = self._match(resource.observed_ids, changes)

			if matched:
				previous_ids = resource.observed_ids

				try:
					resource.update(matched)
				finally:
					if resource in DataManager._resources:
						if not resource.observed_ids:
							DataManager._release(resource, previous_ids)
						elif previous_ids != resource.observed_ids:
							for manager in DataManager.__subclasses__():
								manager()._unsubscribe(previous_ids)
								manager()._subscribe(resource.observed_ids)
					elif previous_ids != resource.observed_ids:
						for manager in DataManager.__subclasses__():
							manager()._unsubscribe(previous_ids)
