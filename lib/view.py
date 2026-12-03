# ==============================================================================
# VIEW
# ==============================================================================
# PURPOSE:
# Maintain a read-only projection of the effective filesystem namespace.
# ==============================================================================

import logging
import os
import weakref
from fnmatch   import fnmatchcase
from functools import partial
from threading import RLock

from .module       import Module
from .resource     import Resource
from .data_manager import DataManager


class View(Module):

	# Populate the projection before exposing it to its consumer.
	# ----------------------------------------------------------------------
	def __init__(
		self,
		directory,        # Namespace to observe.
		mask,             # Filename pattern.
		on_change = None  # Called after the initial population.
	):
		self._directory = directory
		self._mask      = mask
		self._on_change = None
		self._values    = {}
		self._revisions = {}
		self._lock      = RLock()

		roots = directory._view_roots()
		self._resource = Resource(roots | {file.get_path() for _, file in directory._view_files()})
		weakref.finalize(self, self._resource.unsubscribe)
		self._resource.subscribe(partial(View._deliver, weakref.ref(self)))
		self._on_change = on_change

	# Avoid retaining the projection through DataManager's active resources.
	# ----------------------------------------------------------------------
	@staticmethod
	def _deliver(reference, _changes):
		view = reference()

		if view is not None:
			view._update()

	# Select physical carriers before invoking their format loaders.
	# ----------------------------------------------------------------------
	def _is_selected_file(self, file):
		return fnmatchcase(file.get_name(), self._mask)

	# Accept every successfully interpreted value in an ordinary View.
	# ----------------------------------------------------------------------
	def _is_selected_value(self, value):
		return True

	# Recompute effective membership while loading only affected sources.
	# ----------------------------------------------------------------------
	def _update(self):
		with self._lock:
			files = {
				key: file for key, file in self._directory._view_files()
				if self._is_selected_file(file)
			}
			removed = self._values.keys() - files.keys()
			changes = {}

			for key, file in files.items():
				path = file.get_path()

				try:
					stat     = os.stat(path)
					revision = (path, stat.st_mtime_ns, stat.st_size, stat.st_ino)

					if self._revisions.get(key) != revision:
						value = file.load()

						if self._is_selected_value(value):
							changes[key]         = DataManager.CHANGED if key in self._values else DataManager.ADDED
							self._values[key]    = value
							self._revisions[key] = revision
						elif key in self._values:
							removed.add(key)
				except Exception:
					logging.exception('View could not load %s', path)

			for key in removed:
				del self._values[key]
				del self._revisions[key]
				changes[key] = DataManager.REMOVED

			if changes and self._on_change is not None:
				self._on_change(self, changes)

	# Read a selected object by its relative namespace name.
	# ----------------------------------------------------------------------
	def __getitem__(self, key):
		return self._values[key]

	# Iterate over the names present when iteration starts.
	# ----------------------------------------------------------------------
	def __iter__(self):
		return iter(tuple(self._values))

	# Count the objects currently selected.
	# ----------------------------------------------------------------------
	def __len__(self):
		return len(self._values)

	# Check whether a name is currently selected.
	# ----------------------------------------------------------------------
	def __contains__(self, key):
		return key in self._values

	# Read a selected object without requiring the name to exist.
	# ----------------------------------------------------------------------
	def get(
		self,
		key,
		default = None
	):
		return self._values.get(key, default)

	# Expose the current names without exposing mutation.
	# ----------------------------------------------------------------------
	def keys(self):
		return self._values.keys()

	# Expose the current selected objects.
	# ----------------------------------------------------------------------
	def values(self):
		return self._values.values()

	# Expose the current name and object pairs.
	# ----------------------------------------------------------------------
	def items(self):
		return self._values.items()
