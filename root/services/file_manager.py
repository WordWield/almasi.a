# ==============================================================================
# FILE MANAGER
# ==============================================================================
# PURPOSE:
# Observe physical filesystem identities through native watchfiles events.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Native watcher tasks, physical observation and scoped access capture.
# Delegates: Resource registration and delivery to DataManager; effective
# namespace membership and file listing to Directory.
# ==============================================================================

import asyncio
import os
import threading

from functools import partial, partialmethod

from watchfiles import Change, awatch

from almasi import a


class FileManager(a.DataManager):

	_lock                 = threading.RLock()
	_loop                 = None
	_read_tracking_count  = 0
	_write_tracking_count = 0
	_record_reads         = None
	_record_writes        = None
	_saved_reads          = {}
	_saved_writes         = {}

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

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

	# Start physical observation of the requested filesystem identities.
	# ----------------------------------------------------------------------
	def _subscribe(self, ids):
		paths = {identifier for identifier in ids if isinstance(identifier, str)}

		if paths:
			with self._lock:
				if self._loop is None:
					self._watchers = {}
					self._loop     = asyncio.new_event_loop()

					threading.Thread(target=self._loop.run_forever, daemon=True).start()

				self._loop.call_soon_threadsafe(self._add_paths, paths)

		return {path: self.ADDED for path in paths}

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

	# Replace a carrier method only for the duration of a tracking scope.
	# ----------------------------------------------------------------------
	def _install_tracking(self, saved, cls, name, record):
		original = getattr(cls, name)
		saved[(cls, name)] = cls.__dict__.get(name, a.Undefined)
		type.__setattr__(cls, name, partialmethod(partial(record, original)))

	# Restore the original method or its inherited implementation.
	# ----------------------------------------------------------------------
	def _restore_tracking(self, saved):
		for (cls, name), original in reversed(tuple(saved.items())):
			if original is a.Undefined:
				type.__delattr__(cls, name)
			else:
				type.__setattr__(cls, name, original)

		saved.clear()

	# Record successful content access through both cached and uncached loads.
	# ----------------------------------------------------------------------
	def _read_file(self, load, file):
		value = load(file)
		self._record_reads(file.get_path())
		return value

	# Record directory membership when the caller enumerates its carriers.
	# ----------------------------------------------------------------------
	def _read_directory(self, iterate, directory):
		self._record_reads(directory.get_path())
		yield from iterate(directory)

	# Record cached file access that bypasses File.load.
	# ----------------------------------------------------------------------
	def _read_namespace(self, get_attribute, namespace, name):
		value = get_attribute(namespace, name)
		state = get_attribute(namespace, '__dict__')

		if name in state.get('__cached_names__', ()):
			carrier = state['__children__'].get(name)

			if carrier is None and not isinstance(namespace, a.Directory):
				for instance in namespace.__instances__():
					carrier = instance.__children__.get(name)

					if carrier is not None:
						break

			if isinstance(carrier, a.File):
				self._record_reads(carrier.get_path())

		return value

	# Record successful named-file writes without observing external OS events.
	# ----------------------------------------------------------------------
	def _write_file(self, write, directory, name, *args, **kwargs):
		result = write(directory, name, *args, **kwargs)
		self._record_writes(os.path.realpath(directory.join(name)))
		return result

	# Install filesystem read interception once for overlapping scopes.
	# ----------------------------------------------------------------------
	def _start_read_tracking(self, record):
		with self._lock:
			if self._read_tracking_count == 0:
				self._record_reads = record

				try:
					self._install_tracking(self._saved_reads, a.File, 'load', self._read_file)
					self._install_tracking(self._saved_reads, a.Directory, '__iter__', self._read_directory)
					self._install_tracking(self._saved_reads, a.Directory, '__getattribute__', self._read_namespace)
					self._install_tracking(self._saved_reads, a.A, '__getattribute__', self._read_namespace)
				except BaseException:
					self._restore_tracking(self._saved_reads)
					raise

			self._read_tracking_count += 1

	# Restore direct read access when the final tracking scope closes.
	# ----------------------------------------------------------------------
	def _end_read_tracking(self):
		with self._lock:
			self._read_tracking_count -= 1

			if self._read_tracking_count == 0:
				self._restore_tracking(self._saved_reads)

	# Intercept successful file writes and copies only during write tracking.
	# ----------------------------------------------------------------------
	def _start_write_tracking(self, record):
		with self._lock:
			if self._write_tracking_count == 0:
				self._record_writes = record

				try:
					self._install_tracking(self._saved_writes, a.Directory, 'write', self._write_file)
					self._install_tracking(self._saved_writes, a.Directory, 'copy', self._write_file)
				except BaseException:
					self._restore_tracking(self._saved_writes)
					raise

			self._write_tracking_count += 1

	# Restore direct write operations when the final tracking scope closes.
	# ----------------------------------------------------------------------
	def _end_write_tracking(self):
		with self._lock:
			self._write_tracking_count -= 1

			if self._write_tracking_count == 0:
				self._restore_tracking(self._saved_writes)
