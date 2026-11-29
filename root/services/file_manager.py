# ==============================================================================
# FILE MANAGER
# ==============================================================================
# PURPOSE:
# Observe physical filesystem identities through native watchfiles events.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Physical watcher lifetime and interpretation of filesystem changes.
# Delegates: Resource registration and delivery to DataManager; effective
# namespace membership and file listing to Directory.
# ==============================================================================

import asyncio
import os
import threading

from watchfiles import Change, awatch

from almasi import a


class FileManager(a.DataManager):

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Keep native watcher tasks and their lifecycle in one execution context.
	# ----------------------------------------------------------------------
	def __new__(cls):
		instance = super().__new__(cls)

		if '_loop' not in instance.__dict__:
			instance._paths    = set()
			instance._watchers = {}
			instance._loop     = asyncio.new_event_loop()

			threading.Thread(target=instance._loop.run_forever, daemon=True).start()

		return instance

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Watch a physical root and deliver its native changes to DataManager.
	# ----------------------------------------------------------------------
	async def _watch(self, root):
		async for changes in awatch(
			root,
			watch_filter = None,
			debounce     = 100,
			step         = 50,
			rust_timeout = 500
		):
			self.receive_updates(changes)

			removed = {os.path.realpath(path) for change, path in changes if change == Change.deleted}

			if removed:
				self._paths = {
					path for path in self._paths
					if not any(os.path.commonpath((path, deleted)) == deleted for deleted in removed)
				}
				self._reconcile()

	# Share recursive physical watchers without overlapping their roots.
	# ----------------------------------------------------------------------
	def _reconcile(self):
		roots = {os.path.dirname(path) for path in self._paths}
		roots = {
			root for root in roots
			if not any(root != other and os.path.commonpath((root, other)) == other for other in roots)
		}

		for root in roots - self._watchers.keys():
			self._watchers[root] = self._loop.create_task(self._watch(root))

		for root in self._watchers.keys() - roots:
			self._watchers.pop(root).cancel()

	# Apply a physical observation change in the watcher execution context.
	# ----------------------------------------------------------------------
	def _observe(self, ids, active):
		paths = {identifier for identifier in ids if isinstance(identifier, str)}

		if paths:
			if active:
				self._paths.update(paths)
			else:
				self._paths.difference_update(paths)

			self._reconcile()

	# Start watching the filesystem identities requested by DataManager.
	# ----------------------------------------------------------------------
	def _subscribe(self, ids):
		self._loop.call_soon_threadsafe(self._observe, ids.copy(), True)

	# Stop watching filesystem identities no longer needed by any Resource.
	# ----------------------------------------------------------------------
	def _unsubscribe(self, ids):
		self._loop.call_soon_threadsafe(self._observe, ids.copy(), False)

	# Match native filesystem events to observed IDs and express Almasi changes.
	# ----------------------------------------------------------------------
	def _match(
		self,
		ids,     # set[str | int]: observed data IDs
		changes  # set[tuple[Change, str]]: native watchfiles change and path
	):
		paths   = {identifier for identifier in ids if isinstance(identifier, str)}
		matched = {}

		for change, path in changes:
			path = os.path.realpath(path)

			if change == Change.deleted:
				for identifier in paths:
					if os.path.commonpath((identifier, path)) == path:
						matched[identifier] = self.REMOVED
			elif change == Change.added:
				should_add = path in paths or (
					os.path.isfile(path)
					and any(os.path.isdir(identifier) and os.path.commonpath((path, identifier)) == identifier for identifier in paths)
				)

				if should_add and matched.get(path) != self.REMOVED:
					matched[path] = self.ADDED
			elif change == Change.modified and path in paths:
				matched.setdefault(path, self.CHANGED)

		return matched
