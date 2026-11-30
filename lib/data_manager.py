# ==============================================================================
# DATA MANAGER
# ==============================================================================
# PURPOSE:
# Unify observation of all data sources through one active Resource list.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Resource registration, matching dispatch and tracking lifecycle fan-out.
# Delegates: Source observation and instrumentation to subclasses; observed
# membership and delivery to Resource; scoped ID collection to Tracker.
# ==============================================================================

import logging
from contextlib import ExitStack
from threading  import RLock

from .singleton import Singleton


class DataManager(Singleton):

	ADDED   = 'added'
	REMOVED = 'removed'
	CHANGED = 'changed'

	_resources     = []
	_resource_lock = RLock()

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Start source observation and return any initial change mapping.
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

	# Enable source-specific read interception when needed.
	# ----------------------------------------------------------------------
	def _start_read_tracking(self, record):
		return None

	# Release source-specific read interception when no longer needed.
	# ----------------------------------------------------------------------
	def _end_read_tracking(self):
		return None

	# Enable source-specific write interception when needed.
	# ----------------------------------------------------------------------
	def _start_write_tracking(self, record):
		return None

	# Release source-specific write interception when no longer needed.
	# ----------------------------------------------------------------------
	def _end_write_tracking(self):
		return None

	# Roll back completed source hooks if a later source cannot start tracking.
	# ----------------------------------------------------------------------
	@classmethod
	def _start_tracking(cls, operation, record):
		with ExitStack() as rollback:
			for manager in DataManager.__subclasses__():
				source = manager()
				start  = getattr(source, '_start_' + operation + '_tracking')
				end    = getattr(source, '_end_' + operation + '_tracking')

				start(record)
				rollback.callback(end)

			rollback.pop_all()

	# Release every source even when another source's cleanup fails.
	# ----------------------------------------------------------------------
	@classmethod
	def _end_tracking(cls, operation):
		with ExitStack() as cleanup:
			for manager in DataManager.__subclasses__():
				cleanup.callback(getattr(manager(), '_end_' + operation + '_tracking'))

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Register a Resource and start observation of its IDs.
	# ----------------------------------------------------------------------
	@classmethod
	def subscribe(cls, resource):
		initial = {}

		with DataManager._resource_lock:
			DataManager._resources.append(resource)

			for manager in DataManager.__subclasses__():
				changes = manager()._subscribe(resource.observed_ids)

				if changes:
					initial.update(changes)

		if initial:
			resource.receive_updates(initial)

	# Unregister a Resource so sources can release unused observation.
	# ----------------------------------------------------------------------
	@classmethod
	def unsubscribe(cls, resource):
		with DataManager._resource_lock:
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
		with DataManager._resource_lock:
			resources = tuple(DataManager._resources)

		for resource in resources:
			matched = self._match(resource.observed_ids, changes)

			if matched:
				try:
					resource.receive_updates(matched)
				except Exception:
					logging.exception('Resource notification failed')

	# Notify every loaded source when a read tracking scope starts.
	# ----------------------------------------------------------------------
	@classmethod
	def start_read_tracking(cls, record):
		cls._start_tracking('read', record)

	# Notify every loaded source when a read tracking scope ends.
	# ----------------------------------------------------------------------
	@classmethod
	def end_read_tracking(cls):
		cls._end_tracking('read')

	# Notify every loaded source when a write tracking scope starts.
	# ----------------------------------------------------------------------
	@classmethod
	def start_write_tracking(cls, record):
		cls._start_tracking('write', record)

	# Notify every loaded source when a write tracking scope ends.
	# ----------------------------------------------------------------------
	@classmethod
	def end_write_tracking(cls):
		cls._end_tracking('write')
