# ==============================================================================
# FILE MANAGER
# ==============================================================================
# PURPOSE:
# Observe physical filesystem identities through native watchfiles events.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Native filesystem observation and its active physical roots.
# Delegates: Resource registration and delivery to DataManager; effective
# namespace membership and file listing to Directory; read interception to
# FileReadTracking; execution to DataManager's shared Thread.
# ==============================================================================

import logging
import os

from watchfiles import Change, awatch

from almasi import a


class FileManager(a.DataManager):

	_watchers = {}  # Physically observed roots mapped to watcher Futures.

	_read_tracking = a.installers.FileReadTracking  # Native file read interception.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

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

	# Deliver events only while this execution owns the physical root.
	# ----------------------------------------------------------------------
	async def _watch(self, root):
		watch_future = a.Future.get_current()
		try:
			if self._watchers.get(root) is watch_future:
				async for changes in self._watch_changes(root):
					if self._watchers.get(root) is watch_future:
						self.receive_updates(changes)
					else:
						break
		except Exception:
			logging.exception('Filesystem observation failed for %s', root)
			raise
		finally:
			if self._watchers.get(root) is watch_future:
				self._watchers.pop(root)

	# Retain covering native roots and retire those no longer needed.
	# ----------------------------------------------------------------------
	def _observe_paths(self, paths):
		try:
			roots = set()
			for directory in sorted({os.path.dirname(path) for path in paths}, key=len):
				root = next((
					root for root in self._watchers if os.path.commonpath((root, directory)) == root
				), directory)
				if not any(os.path.commonpath((root, other)) == other for other in roots):
					roots.add(root)

			for root in roots - self._watchers.keys():
				self._watchers[root] = self.get_thread().run(self._watch, root)

			for root in self._watchers.keys() - roots:
				self.get_thread().run(self._watchers.pop(root).acancel)
		except Exception:
			logging.exception('Filesystem observation registration failed')
			raise

	# Apply desired physical paths and report the initial Resource membership.
	# ----------------------------------------------------------------------
	def _subscribe(self, ids, initial_ids, affected_ids):
		if ids is not None and any(isinstance(identifier, str) for identifier in affected_ids):
			paths = {identifier for identifier in ids if isinstance(identifier, str)}
			self.get_thread().run(self._observe_paths, paths)

		return dict.fromkeys(
			(identifier for identifier in initial_ids if isinstance(identifier, str)), self.ADDED
		)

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
