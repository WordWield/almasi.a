# ==============================================================================
# FILE MANAGER
# ==============================================================================
# PURPOSE:
# Observe physical filesystem identities through native watchfiles events.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Physical watcher tasks and interpretation of filesystem changes.
# Delegates: Observed IDs and delivery to DataManager and Resource;
# effective namespace membership and file listing to Directory.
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

	# Run all physical watchers in one dedicated execution context.
	# ----------------------------------------------------------------------
	def __new__(cls):
		instance = super().__new__(cls)

		if '_loop' not in instance.__dict__:
			instance._watchers = {}
			instance._loop     = asyncio.new_event_loop()

			threading.Thread(target=instance._loop.run_forever, daemon=True).start()

		return instance

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Deliver native filesystem changes and release watchers of deleted paths.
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

			if any(change == Change.deleted for change, _ in changes):
				self._update_watchers()

	# Keep physical watchers only for roots required by current Resources.
	# ----------------------------------------------------------------------
	def _update_watchers(self):
		roots = {
			path if os.path.isdir(path) else os.path.dirname(path)
			for path in self._get_observed_ids()
			if isinstance(path, str)
		}
		roots = {
			root for root in roots
			if not any(root != other and os.path.commonpath((root, other)) == other for other in roots)
		}

		for root in roots - self._watchers.keys():
			self._watchers[root] = self._loop.create_task(self._watch(root))

		for root in self._watchers.keys() - roots:
			self._watchers.pop(root).cancel()

	# Update physical watchers after a filesystem subscription changes.
	# ----------------------------------------------------------------------
	def _subscribe(self, ids):
		if any(isinstance(identifier, str) for identifier in ids):
			self._loop.call_soon_threadsafe(self._update_watchers)

	# Both lifecycle hooks derive watchers from the same authoritative IDs.
	# ----------------------------------------------------------------------
	_unsubscribe = _subscribe

	# Match native filesystem events to observed IDs and express Almasi changes.
	# ----------------------------------------------------------------------
	def _match(
		self,
		ids,     # set[str | int]: observed data IDs
		changes  # set[tuple[Change, str]]: native watchfiles change and path
	):
		paths   = {identifier for identifier in ids if isinstance(identifier, str)}
		matched = {}

		if paths:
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
