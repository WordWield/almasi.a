# ==============================================================================
# FILE MANAGER
# ==============================================================================
# PURPOSE:
# Observe physical filesystem identities through native watchfiles events.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Native watcher tasks and the paths requiring each task.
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

	# Deliver native events and transfer nested registrations after observation starts.
	# ----------------------------------------------------------------------
	async def _watch(self, root):
		task, registered = self._watchers[root]
		covered = {other for other in self._watchers if other != root and os.path.commonpath((other, root)) == root}

		try:
			async for changes in awatch(
				root,
				watch_filter     = None,
				debounce         = 100,
				step             = 50,
				rust_timeout     = 500,
				yield_on_timeout = True
			):
				for other in covered:
					if other in self._watchers:
						nested_task, nested_paths = self._watchers.pop(other)
						registered.update(nested_paths)
						nested_task.cancel()
				covered.clear()

				if changes:
					self.receive_updates(changes)
					deleted = {event for event in changes if event[0] == Change.deleted}

					if deleted:
						self._remove_paths(self._match(registered, deleted).keys())
		finally:
			if self._watchers.get(root, (None,))[0] is task:
				self._watchers.pop(root)

	# Attach requested IDs to a covering watcher or start a new watcher.
	# ----------------------------------------------------------------------
	def _add_paths(self, paths):
		for path in sorted(paths, key=len):
			directory = os.path.dirname(path)
			root      = min((root for root in self._watchers if os.path.commonpath((root, directory)) == root), key=len, default=directory)

			if root not in self._watchers:
				self._watchers[root] = (self._loop.create_task(self._watch(root)), set())

			self._watchers[root][1].add(path)

	# Release requested IDs and stop watchers with no remaining registrations.
	# ----------------------------------------------------------------------
	def _remove_paths(self, paths):
		for root, (task, registered) in tuple(self._watchers.items()):
			registered.difference_update(paths)
			if not registered:
				self._watchers.pop(root)
				task.cancel()

	# Start physical observation of the requested filesystem identities.
	# ----------------------------------------------------------------------
	def _subscribe(self, ids):
		paths = {identifier for identifier in ids if isinstance(identifier, str)}

		if paths:
			self._loop.call_soon_threadsafe(self._add_paths, paths)

	# Release physical observation of filesystem identities no longer needed.
	# ----------------------------------------------------------------------
	def _unsubscribe(self, ids):
		paths = {identifier for identifier in ids if isinstance(identifier, str)}

		if paths:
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
