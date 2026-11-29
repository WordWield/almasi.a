# ==============================================================================
# TRACKER
# ==============================================================================
# PURPOSE:
# A computation discovers the data it depends on by reading or writing it.
# File and O access have different interception points but both discover IDs.
# Collect those IDs once, in the caller's scope, and replace the Resource's
# dependencies without replacing its identity or restarting its subscriber.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Read/write scope isolation, nested collection and publication of IDs.
# Delegates: Access interception and committed-write reporting to the sources;
# observation lifetime and membership to Resource.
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

	# Async tasks sharing a thread must not collect each other's accesses.
	# Outside an event loop, the current thread is the execution context.
	# ----------------------------------------------------------------------
	def _current_task(self):
		try:
			task = asyncio.current_task()
		except RuntimeError:
			task = None

		return task

	# Ordinary accesses do not create tracking state when nobody is tracking.
	# ----------------------------------------------------------------------
	def _scopes(self):
		scopes = getattr(self._thread, 'scopes', {})
		result = scopes.get(self._current_task(), ()) if scopes else ()

		return result

	# Reads and writes need the same scope machinery. Only a completed scope
	# replaces dependencies; failed recomputation leaves the previous set.
	# ----------------------------------------------------------------------
	@contextmanager
	def _track(self, kind, resource):
		resource = a.Resource() if resource is None else resource
		ids      = set()

		task   = self._current_task()
		scopes = self._thread.__dict__.setdefault('scopes', {})
		stack  = scopes.setdefault(task, [])

		stack.append((kind, ids))

		try:
			yield resource
		finally:
			stack.pop()

			if not stack:
				del scopes[task]

		resource.replace(ids)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# A read computation can discover a different set of dependencies every
	# time without creating another observation or losing its subscriber.
	# ----------------------------------------------------------------------
	def track_reads(self, resource=None):
		return self._track('read', resource)

	# A successful write scope observes surviving data, not an operation log.
	# Sources must report committed local writes in the caller's context.
	# ----------------------------------------------------------------------
	def track_writes(self, resource=None):
		return self._track('write', resource)

	# Cached and uncached reads alike must report the identity to every
	# enclosing read scope, not only the innermost computation.
	# ----------------------------------------------------------------------
	def record_read(self, identifier):
		for kind, ids in self._scopes():
			if kind == 'read':
				ids.add(identifier)

	# The existing O commit path reports batches. Removed data must not stay
	# in the collected set, and remote notifications are not local writes.
	# ----------------------------------------------------------------------
	def record_write(self, changes):
		for kind, ids in self._scopes():
			if kind == 'write':
				for identifier, change in changes.items():
					if change == a.DataManager.REMOVED:
						ids.discard(identifier)
					else:
						ids.add(identifier)
