# ==============================================================================
# VIEW
# ==============================================================================
# PURPOSE:
# Maintain a read-only projection of the effective filesystem namespace.
# ==============================================================================

import logging
import os
import weakref

from fnmatch import fnmatchcase
from functools import partial
from threading import RLock

from .module import Module
from .resource import Resource
from .data_manager import DataManager


class View(Module):

	# Populate the projection before exposing it to its consumer.
	# ----------------------------------------------------------------------
	def __init__(self, directory, mask, on_change=None):
		self._directory = directory
		self._mask      = mask
		self._on_change = on_change
		self._values    = {}
		self._sources   = {}
		self._lock      = RLock()
		self._initial   = True

		roots = directory._view_roots()
		self._resource = Resource(roots | {file.get_path() for _, file in directory._view_files()})
		weakref.finalize(self, self._resource.unsubscribe)
		self._resource.subscribe(partial(View._deliver, weakref.ref(self)))
		self._refresh({})
		self._initial = False

	# Avoid retaining the projection through DataManager's active resources.
	# ----------------------------------------------------------------------
	@staticmethod
	def _deliver(reference, changes):
		view = reference()

		if view is not None:
			view._refresh(changes)

	# Select physical carriers before invoking their format loaders.
	# ----------------------------------------------------------------------
	def _select_file(self, file):
		return fnmatchcase(file.get_name(), self._mask)

	# Accept every successfully interpreted value in an ordinary View.
	# ----------------------------------------------------------------------
	def _select_value(self, value):
		return True

	# Recompute effective membership while loading only affected sources.
	# ----------------------------------------------------------------------
	def _refresh(self, changes):
		with self._lock:
			directory = self._directory

			for path in changes:
				if isinstance(path, str) and path not in directory._view_roots():
					parent = directory.get_lib().Directory(directory.get_lib(), os.path.dirname(path), directory.get_route())
					parent._invalidate_children(path)

			files = {key: file for key, file in directory._view_files() if self._select_file(file)}
			events = {}

			for key in tuple(self._values):
				if key not in files:
					del self._values[key]
					del self._sources[key]
					events[key] = DataManager.REMOVED

			for key, file in files.items():
				path = file.get_path()

				try:
					stat = os.stat(path)
					source = (path, stat.st_mtime_ns, stat.st_size, stat.st_ino)

					if self._sources.get(key) != source:
						value = file.load()

						if self._select_value(value):
							events[key] = DataManager.CHANGED if key in self._values else DataManager.ADDED
							self._values[key]  = value
							self._sources[key] = source
						elif key in self._values:
							del self._values[key]
							del self._sources[key]
							events[key] = DataManager.REMOVED
				except Exception:
					logging.exception('View source load failed: %s', path)

			if events and not self._initial and self._on_change is not None:
				self._on_change(self, events)

	# Expose only read-only mapping operations.
	# ----------------------------------------------------------------------
	def __getitem__(self, key):
		return self._values[key]

	def __iter__(self):
		return iter(tuple(self._values))

	def __len__(self):
		return len(self._values)

	def __contains__(self, key):
		return key in self._values

	def get(self, key, default=None):
		return self._values.get(key, default)

	def keys(self):
		return self._values.keys()

	def values(self):
		return self._values.values()

	def items(self):
		return self._values.items()
