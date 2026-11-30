# ==============================================================================
# FILE MANAGER
# ==============================================================================
# PURPOSE:
# Observe physical filesystem identities through native watchfiles events.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Native watcher tasks, path registrations and scoped file read interception.
# Delegates: Resource registration and delivery to DataManager; effective
# namespace membership and file listing to Directory.
# ==============================================================================

import asyncio
import os
import threading
from functools import partial

from watchfiles import Change, awatch

from almasi import a


class FileManager(a.DataManager):

	_loop = None
	_lock = threading.Lock()

	_tracking_lock       = threading.RLock()
	_read_tracking_count = 0
	_record              = None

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

	# Find the supplying file of an existing realized namespace binding.
	# ----------------------------------------------------------------------
	@staticmethod
	def _get_cached_file(namespace, name):
		state = namespace.__dict__
		child = None

		if name in state.get('__cached_names__', ()):
			child = state['__children__'].get(name)

			if child is None and not isinstance(namespace, a.Directory):
				for layer in namespace.__instances__():
					child = layer.__children__.get(name)
					if child is not None: break

		return child if isinstance(child, a.File) else None

	# Return the cached value and report only file-backed bindings.
	# ----------------------------------------------------------------------
	@staticmethod
	def _read_cached(name, namespace):
		state = namespace.__dict__

		if name in state:
			result = state[name]
			record = FileManager._record

			if record is not None:
				file = FileManager._get_cached_file(namespace, name)

				if file is not None:
					record(file.get_path())
		else:
			raise AttributeError(name)

		return result

	# Preserve ordinary assignments when a descriptor shadows another face.
	# ----------------------------------------------------------------------
	@staticmethod
	def _set_cached(name, namespace, value):
		namespace.__dict__[name] = value

	# Preserve ordinary deletion of the underlying instance binding.
	# ----------------------------------------------------------------------
	@staticmethod
	def _delete_cached(name, namespace):
		if name in namespace.__dict__:
			del namespace.__dict__[name]
		else:
			raise AttributeError(name)

	# Intercept only class/name pairs backed by a discovered file.
	# ----------------------------------------------------------------------
	@classmethod
	def _install_descriptor(cls, namespace, name):
		owner = type(namespace)

		with cls._tracking_lock:
			if cls._record is not None and not any(name in vars(base) for base in owner.__mro__):
				if cls._get_cached_file(namespace, name) is not None:
					setattr(owner, name, property(
						partial(cls._read_cached, name),
						partial(cls._set_cached, name),
						partial(cls._delete_cached, name)
					))
					cls._descriptors.add((owner, name))

	# Discover newly realized file bindings without touching native cache hits.
	# ----------------------------------------------------------------------
	@staticmethod
	def _read_missing(namespace, name):
		read = FileManager._directory_getattr if isinstance(namespace, a.Directory) else FileManager._library_getattr

		result = read(namespace, name)
		FileManager._install_descriptor(namespace, name)

		return result

	# Track explicit reads and the initial load of a namespace file.
	# ----------------------------------------------------------------------
	@staticmethod
	def _read_file(file):
		result = FileManager._file_read(file)
		record = FileManager._record

		if record is not None:
			record(file.get_path())

		return result

	# Install file descriptors only while at least one read scope is active.
	# ----------------------------------------------------------------------
	def _start_read_tracking(self, record):
		with FileManager._tracking_lock:
			if FileManager._read_tracking_count == 0:
				FileManager._record            = record
				FileManager._descriptors       = set()
				FileManager._library_getattr   = type(a).__getattr__
				FileManager._directory_getattr = a.Directory.__getattr__
				FileManager._file_read         = a.File.read

				type(a).__getattr__     = FileManager._read_missing
				a.Directory.__getattr__ = FileManager._read_missing
				a.File.read             = FileManager._read_file

				for namespace in tuple(a.Directory.__namespace_faces__):
					for name in tuple(namespace.__cached_names__):
						FileManager._install_descriptor(namespace, name)

			FileManager._read_tracking_count += 1

	# Restore native lookup after the final active read scope.
	# ----------------------------------------------------------------------
	def _end_read_tracking(self):
		with FileManager._tracking_lock:
			FileManager._read_tracking_count -= 1

			if FileManager._read_tracking_count == 0:
				FileManager._record = None

				type(a).__getattr__     = FileManager._library_getattr
				a.Directory.__getattr__ = FileManager._directory_getattr
				a.File.read             = FileManager._file_read

				for owner, name in FileManager._descriptors:
					delattr(owner, name)

				FileManager._descriptors.clear()
