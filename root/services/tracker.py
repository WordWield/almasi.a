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

	_thread       = threading.local()
	_file_changes = a.services.FileChangeQueue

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
					for collection in collections:
						collection.add(ids)
				else:
					for collection in collections:
						collection.update(ids)

	# Queue file reads for the submitting scopes; record other IDs directly.
	# ----------------------------------------------------------------------
	def _record_reads(self, ids):
		if type(ids) is str:
			collections = self._get_active_id_collections('read')

			if collections:
				self._file_changes.submit([ids], tuple(collection.update for collection in collections))
		else:
			self._record('read', ids)

	# Collect IDs successfully written in the current execution context.
	# ----------------------------------------------------------------------
	def _record_writes(self, ids):
		self._record('write', ids)

	# Collect identities until exit and publish completed Resource dependencies.
	# ----------------------------------------------------------------------
	@contextmanager
	def _track(self, resource, operation, start, end, record):
		resource    = a.Resource() if resource is None else resource
		collections = self._get_active_id_collections(operation, create=True)
		ids         = set()

		try:
			start(record)
			collections.append(ids)

			try:
				yield resource
			finally:
				try:
					if operation == 'read': self._file_changes.flush()
				finally:
					collections.pop()
					end()
		finally:
			if not collections:
				del self._thread.scopes[(self._get_current_task(), operation)]

		if resource.observed_ids != ids:
			callback = resource.callback
			resource.unsubscribe()
			resource.observed_ids = ids

			if callback is not None and ids:
				resource.subscribe(callback)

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
