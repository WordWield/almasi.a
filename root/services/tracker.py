# ==============================================================================
# TRACKER
# ==============================================================================
# PURPOSE:
# Collect the data identities accessed within a caller-owned execution scope.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Read/write scope isolation and collected identities.
# Delegates: Source instrumentation to DataManager; observation to Resource.
# ==============================================================================

import asyncio
import threading

from contextlib import contextmanager

from almasi import a


class Tracker(a.Singleton):

	_thread = threading.local()

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Identify the current async task independently of synchronous execution.
	# ----------------------------------------------------------------------
	def _get_current_task(self):
		try:
			task = asyncio.current_task()
		except RuntimeError:
			task = None

		return task

	# Find the ID collections receiving this operation in the current context.
	# ----------------------------------------------------------------------
	def _get_active_id_collections(self, operation, create=False):
		scopes = getattr(self._thread, 'scopes', None)

		if scopes is None and create:
			scopes = self._thread.scopes = {}

		collections = ()

		if scopes or create:
			key = (self._get_current_task(), operation)

			if create:
				collections = scopes.setdefault(key, [])
			else:
				collections = scopes.get(key, ())

		return collections

	# Record one identity or a batch in every enclosing matching scope.
	# ----------------------------------------------------------------------
	def _record(self, operation, ids):
		if ids is not None:
			collections = self._get_active_id_collections(operation)

			if collections:
				if type(ids) is int or type(ids) is str:
					for _, collection in collections:
						collection.add(ids)
				else:
					for _, collection in collections:
						collection.update(ids)

	# Collect IDs read in the current execution context.
	# ----------------------------------------------------------------------
	def _record_reads(self, ids):
		self._record('read', ids)

	# Collect IDs successfully written in the current execution context.
	# ----------------------------------------------------------------------
	def _record_writes(self, ids):
		self._record('write', ids)

	# Collect candidate dependencies and publish them after successful execution.
	# ----------------------------------------------------------------------
	@contextmanager
	def _track(self, resource, operation, start, end, record):
		resource    = a.Resource() if resource is None else resource
		collections = self._get_active_id_collections(operation, create=True)
		ids         = set()

		try:
			start(record)
			collections.append((resource, ids))
			try:
				yield resource
			finally:
				collections.pop()
				end()
		finally:
			if not collections:
				del self._thread.scopes[(self._get_current_task(), operation)]

		# An enclosing scope of the same Resource owns its final replacement.
		# ----------------------------------------------------------------------
		if not any(
			owner is resource
			for (task, _), active in self._thread.scopes.items()
			if task is self._get_current_task()
			for owner, _ in active
		):
			resource.update_ids(ids)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Discover the IDs read by a computation as Resource dependencies.
	# ----------------------------------------------------------------------
	@contextmanager
	def track_reads(self, resource=None):
		with self._track(
			resource,
			'read',
			a.DataManager.start_read_tracking,
			a.DataManager.end_read_tracking,
			self._record_reads
		) as resource:
			yield resource

	# Discover committed write IDs as Resource dependencies.
	# ----------------------------------------------------------------------
	@contextmanager
	def track_writes(self, resource=None):
		with self._track(
			resource,
			'write',
			a.DataManager.start_write_tracking,
			a.DataManager.end_write_tracking,
			self._record_writes
		) as resource:
			yield resource
