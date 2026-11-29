# ==============================================================================
# CHANGE QUEUE
# ==============================================================================
# PURPOSE:
# Reduce repeated notification work by coalescing compatible changes.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: One queue, worker, accumulation window and ordered change coalescing.
# Delegates: Change meaning, group meaning and processing to the receiver.
# ==============================================================================

import logging
from math      import isfinite
from queue     import SimpleQueue
from threading import Thread
from time      import sleep

from .module import Module


class ChangeQueue(Module):

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Start an independent delivery worker with an explicit accumulation window.
	# ----------------------------------------------------------------------
	def __init__(self, on_change, interval_ms=100):
		if callable(on_change):
			if type(interval_ms) in (int, float):
				if isfinite(interval_ms) and interval_ms >= 0:
					self._on_change = on_change
					self._interval  = interval_ms / 1000
					self._queue     = SimpleQueue()

					Thread(
						target = self._run_worker_loop,
						name   = 'change-queue',
						daemon = True
					).start()
				else:
					raise ValueError('interval_ms must be finite and nonnegative')
			else:
				raise TypeError('interval_ms must be an int or float')
		else:
			raise TypeError('on_change must be callable')

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Deliver a coalesced batch while isolating receiver failures.
	# ----------------------------------------------------------------------
	def _notify(self, changes, group):
		try:
			self._on_change(frozenset(changes) if isinstance(changes, set) else changes, group)
		except Exception:
			logging.exception('ChangeQueue callback failed')

	# Own the worker's merged batch without copying on the producer thread.
	# ----------------------------------------------------------------------
	def _copy_changes(self, changes):
		if changes is None:
			result = None
		elif isinstance(changes, dict):
			result = changes.copy()
		else:
			result = set(changes)

		return result

	# Detect conflicting changes of the same identity before merging batches.
	# ----------------------------------------------------------------------
	def _has_conflict(self, before, after):
		result = False

		if before is not None and after is not None:
			is_mapping = isinstance(before, dict)
			result     = is_mapping != isinstance(after, dict) or (
				is_mapping and not before.keys().isdisjoint(after) and any(
					before.get(identifier, change) != change for identifier, change in after.items()
				)
			)

		return result

	# Preserve group and conflicting-change boundaries while combining repeats.
	# ----------------------------------------------------------------------
	def _dispatch(self, first, count):
		changes, group = first
		changed        = self._copy_changes(changes)

		for _ in range(count):
			changes, origin = self._queue.get_nowait()

			if origin != group or self._has_conflict(changed, changes):
				self._notify(changed, group)
				changed = self._copy_changes(changes)
				group   = origin
			elif changes is None:
				changed = None
			elif changed is not None:
				changed.update(changes)

		self._notify(changed, group)

	# Deliver finite bursts without polling or extending the accumulation window.
	# ----------------------------------------------------------------------
	def _run_worker_loop(self):
		while True:
			first = self._queue.get()
			sleep(self._interval)
			self._dispatch(first, self._queue.qsize())

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Queue a change batch or full invalidation without visiting its IDs.
	# ----------------------------------------------------------------------
	def submit(self, changes, group=None):
		if changes is None or isinstance(changes, (dict, list, set, frozenset)):
			if changes is None or changes:
				self._queue.put((changes, group))
		else:
			raise TypeError('changes must be a dict, list, set, frozenset or None')
