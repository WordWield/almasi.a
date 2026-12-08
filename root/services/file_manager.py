# ==============================================================================
# FILE MANAGER
# ==============================================================================
# PURPOSE:
# Observe physical filesystem identities through native watchfiles events.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Native watcher tasks and the paths requiring each task.
# Delegates: Resource registration and delivery to DataManager; effective
# namespace membership and file listing to Directory; read interception to
# FileReadTracking.
# ==============================================================================

import asyncio
import os
import threading

from watchfiles import Change, awatch

from almasi import a


class FileManager(a.DataManager):

	_loop = None
	_lock = threading.Lock()

	_read_tracking = a.installers.FileReadTracking

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Start one observation context only when a filesystem path is subscribed.
	# ----------------------------------------------------------------------
	def _start_loop(self):
		with self._lock:
			if self._loop is None:
				self._watchers = {}
				self._loop     = asyncio.new_event_loop()

				threading.Thread(target=self._loop.run_forever, daemon=True).start()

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
	async def _watch(self, root):
		task, registered = self._watchers[root]

		try:
			async for changes in self._watch_changes(root):
				self.receive_updates(changes)
				deleted = {event for event in changes if event[0] == Change.deleted}

				if deleted:
					self._remove_paths(identifier for identifier, change in self._match(registered, deleted).items()
						if change == self.REMOVED)
		finally:
			if self._watchers.get(root, (None,))[0] is task:
				self._watchers.pop(root)

	# Attach requested IDs to a covering watcher or replace covered watchers.
	# ----------------------------------------------------------------------
	def _add_paths(self, paths):
		for path in sorted(paths, key=len):
			directory = os.path.dirname(path)
			root      = next((root for root in self._watchers if os.path.commonpath((root, directory)) == root), directory)

			if root not in self._watchers:
				registered = set()

				for other in tuple(self._watchers):
					if os.path.commonpath((root, other)) == root:
						task, nested_paths = self._watchers.pop(other)
						registered.update(nested_paths)
						task.cancel()

				self._watchers[root] = (self._loop.create_task(self._watch(root)), registered)

			self._watchers[root][1].add(path)

	# Release requested IDs and stop watchers with no remaining registrations.
	# ----------------------------------------------------------------------
	def _remove_paths(self, paths):
		for root, (task, registered) in tuple(self._watchers.items()):
			registered.difference_update(paths)
			if not registered:
				self._watchers.pop(root)
				task.cancel()

	# Start observing requested paths and report their initial membership.
	# ----------------------------------------------------------------------
	def _subscribe(self, ids):
		paths = {identifier for identifier in ids if isinstance(identifier, str)}

		if paths:
			self._start_loop()
			self._loop.call_soon_threadsafe(self._add_paths, paths)

		return dict.fromkeys(paths, self.ADDED)

	# Release physical observation of filesystem identities no longer needed.
	# ----------------------------------------------------------------------
	def _unsubscribe(self, ids):
		paths = {identifier for identifier in ids if isinstance(identifier, str)}

		if paths and self._loop is not None:
			self._loop.call_soon_threadsafe(self._remove_paths, paths)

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
