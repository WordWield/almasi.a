# ==============================================================================
# VIEW
# ==============================================================================
# PURPOSE:
# Maintain a read-only projection of the effective filesystem namespace.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Selected values, source revisions and publication of catalog versions.
# Delegates: Discovery to Directory, loading to carriers, observation to Resource.
# ==============================================================================

import logging
import os
import weakref
from asyncio   import CancelledError
from fnmatch   import fnmatchcase
from threading import RLock

from .module       import Module
from .resource     import Resource
from .data_manager import DataManager


class View(Module):

	_directory = None  # Effective namespace supplying the projection.
	_filter    = None  # Source selection before loading its value.
	_recursive = False # Whether the projection includes nested namespace members.
	_on_change = None  # Consumer notification after catalog publication.
	_values    = None  # Current published mapping of relative names to values.
	_revisions = None  # Last successful source revision for each selected name.
	_lock      = None  # Serializes publication of catalog versions.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Populate the projection before exposing it to its consumer.
	# ----------------------------------------------------------------------
	def __init__(
		self,
		directory,         # Namespace to observe.
		mask,              # Basename glob or callable selecting a FilesystemItem.
		on_change = None,  # Called after the initial population.
		recursive = False  # Include nested namespace members when True.
	):
		if isinstance(mask, str) or callable(mask):
			self._directory = directory
			self._filter    = mask
			self._recursive = recursive
			self._values    = {}
			self._revisions = {}
			self._lock      = RLock()

			roots = directory._view_roots()
			resource = Resource(roots | {item.get_path() for _, item in directory._view_items(recursive=recursive)})
			with self._lock:
				self._update()
				self._on_change = on_change

			worker_thread   = DataManager.get_thread()
			consumer_future = worker_thread.run(View._deliver, weakref.ref(self), resource)
			weakref.finalize(self, worker_thread.run, consumer_future.acancel, CancelledError())
		else:
			raise TypeError('View mask must be a string or callable')

	# Read a selected object by its relative namespace name.
	# ----------------------------------------------------------------------
	def __getitem__(self, key):
		return self._values[key]

	# Iterate over the names present when iteration starts.
	# ----------------------------------------------------------------------
	def __iter__(self):
		return iter(self._values)

	# Count the objects currently selected.
	# ----------------------------------------------------------------------
	def __len__(self):
		return len(self._values)

	# Check whether a name is currently selected.
	# ----------------------------------------------------------------------
	def __contains__(self, key):
		return key in self._values

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Avoid retaining the projection through DataManager's active resources.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _deliver(reference, resource):
		async for _ in DataManager.stream(resource, values=False):
			view = reference()
			if view is not None:
				try:
					view._update()
				except Exception:
					logging.exception('View update failed')
				finally:
					del view
			else:
				break

	# Select the source before realizing its content.
	# ----------------------------------------------------------------------
	def _is_selected_source(self, item):
		return self._filter(item) if callable(self._filter) else fnmatchcase(item.get_name(), self._filter)

	# Accept every successfully interpreted value in an ordinary View.
	# ----------------------------------------------------------------------
	def _is_selected_value(self, value):
		return True

	# Recompute effective membership while loading only affected sources.
	# ----------------------------------------------------------------------
	def _update(self):
		with self._lock:
			items = {
				key: item for key, item in self._directory._view_items(recursive=self._recursive)
				if self._is_selected_source(item)
			}

			values  = self._values.copy()
			removed = values.keys() - items.keys()
			changes = {}

			for key, item in items.items():
				path = item.get_path()

				try:
					stat     = os.stat(path)
					revision = (path, stat.st_dev, stat.st_ino)

					if not item.is_directory():
						revision += (stat.st_mtime_ns, stat.st_size)

					if self._revisions.get(key) != revision:
						value = item.load()

						if self._is_selected_value(value):
							changes[key]        = DataManager.CHANGED if key in values else DataManager.ADDED
							values[key]         = value
							self._revisions[key] = revision
						elif key in values:
							removed.add(key)
				except Exception:
					logging.exception('View could not load %s', path)

			for key in removed:
				del values[key]
				del self._revisions[key]
				changes[key] = DataManager.REMOVED

			if changes:
				self._values = values

				if self._on_change is not None:
					self._on_change(self, changes)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Read a selected object without requiring the name to exist.
	# ----------------------------------------------------------------------
	def get(
		self,
		key,            # Relative namespace name.
		default = None  # Value returned for an absent name.
	):
		return self._values.get(key, default)

	# Retain the names of one published catalog version.
	# ----------------------------------------------------------------------
	def keys(self):
		return self._values.keys()

	# Retain the objects of one published catalog version.
	# ----------------------------------------------------------------------
	def values(self):
		return self._values.values()

	# Retain the name and object pairs of one published catalog version.
	# ----------------------------------------------------------------------
	def items(self):
		return self._values.items()
