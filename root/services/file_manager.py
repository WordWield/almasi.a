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

	_loop = None
	_lock = threading.Lock()

	_read_tracking_count = 0
	_record_reads        = None
	_original_file_load  = None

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

	# Deliver native filesystem changes and release deleted registrations.
	# ----------------------------------------------------------------------
	async def _watch(self, root):
		task, registered = self._watchers[root]

		try:
			async for changes in awatch(
				root,
				watch_filter = None,
				debounce     = 100,
				step         = 50
			):
				self.receive_updates(changes)
				deleted = {event for event in changes if event[0] == Change.deleted}

				if deleted:
					self._remove_paths(self._match(registered, deleted).keys())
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

	# Record a cached namespace binding without reloading its physical file.
	# ----------------------------------------------------------------------
	@staticmethod
	def _read_namespace_attribute(namespace, name):
		result = object.__getattribute__(namespace, name)
		state  = object.__getattribute__(namespace, '__dict__')

		if name in state.get('__cached_names__', ()):
			carrier = state['__children__'].get(name)

			if carrier is None and isinstance(namespace, type(a)):
				for layer in namespace.__instances__():
					carrier = layer.__children__.get(name)
					if carrier is not None:
						break

			if isinstance(carrier, a.File):
				FileManager._record_reads(carrier.get_path())

		return result

	# Record explicit and first-time namespace reads before invoking the loader.
	# ----------------------------------------------------------------------
	@staticmethod
	def _read_file(file):
		FileManager._record_reads(file.get_path())

		return FileManager._original_file_load(file)

	# Install file access interception only while read scopes exist.
	# ----------------------------------------------------------------------
	def _start_read_tracking(self, record):
		with self._lock:
			if self._read_tracking_count == 0:
				FileManager._record_reads       = record
				FileManager._original_file_load = a.File.load

				type(a).__getattribute__     = FileManager._read_namespace_attribute
				a.Directory.__getattribute__ = FileManager._read_namespace_attribute
				a.File.load                  = FileManager._read_file

			self._read_tracking_count += 1

	# Restore native attribute access after the last scope exits.
	# Keep the recording callable available to already executing reads.
	# ----------------------------------------------------------------------
	def _end_read_tracking(self):
		with self._lock:
			self._read_tracking_count -= 1

			if self._read_tracking_count == 0:
				del type(a).__getattribute__
				del a.Directory.__getattribute__
				a.File.load = FileManager._original_file_load
