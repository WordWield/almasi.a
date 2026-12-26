# ==============================================================================
# FILE MANAGER
# ==============================================================================
# PURPOSE:
# Observe physical filesystem identities through native watchfiles events.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Native filesystem observation and the paths requiring each watcher.
# Delegates: Resource registration and delivery to DataManager; effective
# namespace membership and file listing to Directory; read interception to
# FileReadTracking; execution and cancellation to Thread and Future.
# ==============================================================================

import logging
import os
from threading import Lock

from watchfiles import Change, awatch

from almasi import a


class FileManager(a.DataManager):

	_thread   = None    # Shared execution destination for filesystem observation.
	_lock     = Lock()  # Serialize lazy startup across subscribing threads.
	_watchers = None    # Active roots mapped to their execution and registered paths.

	_read_tracking = a.installers.FileReadTracking  # Native file read interception.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Start one observation context only when a filesystem path is subscribed.
	# ----------------------------------------------------------------------
	def _start_thread(self):
		with self._lock:
			if self._thread is None:
				self._watchers = {}
				self._thread   = a.Thread(daemon=True)
				self._thread.start()

	# Report a disappearing root even if native observation has not begun.
	# ----------------------------------------------------------------------
	async def _watch_changes(self, root):
		try:
			async for changes in awatch(
				root,
				watch_filter = None,
				debounce     = 100,
				step         = 50
			):
				yield changes
		except FileNotFoundError:
			if not os.path.exists(root):
				yield {(Change.deleted, root)}
			else:
				raise

	# Deliver native filesystem changes and release deleted registrations.
	# ----------------------------------------------------------------------
	async def _watch(self, root, registered):
		try:
			if self._watchers.get(root, (None, None))[1] is registered:
				async for changes in self._watch_changes(root):
					if self._watchers.get(root, (None, None))[1] is registered:
						self.receive_updates(changes)
						deleted = {event for event in changes if event[0] == Change.deleted}

						if deleted:
							self._remove_paths({
								identifier for identifier, change in self._match(registered, deleted).items()
								if change == self.REMOVED
							})
					else:
						break
		except Exception:
			logging.exception('Filesystem observation failed for %s', root)
			raise
		finally:
			if self._watchers.get(root, (None, None))[1] is registered:
				self._watchers.pop(root)

	# Attach requested IDs to a covering watcher or replace covered watchers.
	# ----------------------------------------------------------------------
	def _add_paths(self, paths):
		try:
			for path in sorted(paths, key=len):
				directory = os.path.dirname(path)
				root      = next((root for root in self._watchers if os.path.commonpath((root, directory)) == root), directory)

				if root not in self._watchers:
					registered = set()

					for other in tuple(self._watchers):
						if os.path.commonpath((root, other)) == root:
							watch_future, nested_paths = self._watchers.pop(other)
							registered.update(nested_paths)
							self._thread.run(watch_future.acancel)

					watch_future = self._thread.run(self._watch, root, registered)
					self._watchers[root] = (watch_future, registered)

				self._watchers[root][1].add(path)
		except Exception:
			logging.exception('Filesystem observation registration failed')
			raise

	# Release requested IDs and stop watchers with no remaining registrations.
	# ----------------------------------------------------------------------
	def _remove_paths(self, paths):
		try:
			for root, (watch_future, registered) in tuple(self._watchers.items()):
				registered.difference_update(paths)
				if not registered:
					self._watchers.pop(root)
					self._thread.run(watch_future.acancel)
		except Exception:
			logging.exception('Filesystem observation retirement failed')
			raise

	# Start observing requested paths and report their initial membership.
	# ----------------------------------------------------------------------
	def _subscribe(self, ids):
		paths = {identifier for identifier in ids if isinstance(identifier, str)}

		if paths:
			self._start_thread()
			self._thread.run(self._add_paths, paths)

		return dict.fromkeys(paths, self.ADDED)

	# Release physical observation of filesystem identities no longer needed.
	# ----------------------------------------------------------------------
	def _unsubscribe(self, ids):
		paths = {identifier for identifier in ids if isinstance(identifier, str)}

		if paths and self._thread is not None:
			self._thread.run(self._remove_paths, paths)

	# Match native filesystem events to observed IDs and express Almasi changes.
	# ----------------------------------------------------------------------
	def _match(self, ids, changes):
		paths   = {identifier for identifier in ids if isinstance(identifier, str)}
		matched = {}

		if paths:
			for change, path in changes:
				path = os.path.realpath(path)

				if change == Change.deleted:
					for identifier in paths:
						if os.path.commonpath((identifier, path)) == path:
							matched[identifier] = self.CHANGED if os.path.exists(identifier) else self.REMOVED
						elif os.path.isdir(identifier) and os.path.commonpath((identifier, path)) == identifier:
							if os.path.exists(path):
								matched[path] = self.CHANGED if path in paths else self.ADDED
							else:
								matched[path] = self.REMOVED
				else:
					is_observed = path in paths or any(
						os.path.isdir(identifier) and os.path.commonpath((path, identifier)) == identifier
						for identifier in paths
					)

					if is_observed:
						if change == Change.modified:
							matched.setdefault(path, self.CHANGED)
						elif change == Change.added and (path in paths or os.path.exists(path)) and matched.get(path) != self.REMOVED:
							matched[path] = self.CHANGED if path in paths else self.ADDED

		return matched

	# Activate file read observation for the current tracking scope.
	# ----------------------------------------------------------------------
	def _start_read_tracking(self, record):
		self._read_tracking.install(record)

	# Release file read observation for the completed scope.
	# ----------------------------------------------------------------------
	def _end_read_tracking(self):
		self._read_tracking.uninstall()
