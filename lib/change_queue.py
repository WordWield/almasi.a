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
			self._on_change(changes, group)
		except Exception:
			logging.exception('ChangeQueue callback failed')

	# Detect conflicting changes of the same identity before merging batches.
	# ----------------------------------------------------------------------
	def _has_conflict(self, before, after):
		return not before.keys().isdisjoint(after) and any(
			before.get(identifier, change) != change for identifier, change in after.items()
		)

	# Preserve group and conflicting-change boundaries while combining repeats.
	# ----------------------------------------------------------------------
	def _dispatch(self, first, count):
		changes, group = first
		changed        = changes.copy()

		for _ in range(count):
			changes, origin = self._queue.get_nowait()

			if origin != group or self._has_conflict(changed, changes):
				self._notify(changed, group)
				changed = {}
				group   = origin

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

	# Queue an owned change dictionary without copying or visiting its IDs.
	# ----------------------------------------------------------------------
	def submit(self, changes, group=None):
		if isinstance(changes, dict):
			if changes:
				self._queue.put((changes, group))
		else:
			raise TypeError('changes must be a dict')
