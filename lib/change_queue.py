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
from threading import Event, Thread, current_thread

from .module import Module


class ChangeQueue(Module):

	_flush_marker = object()  # Ordered callback completion barrier.
	_stop_marker  = object()  # Terminal queue entry, admitted only after draining.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Start an independent delivery worker with an explicit accumulation window.
	# ----------------------------------------------------------------------
	def __init__(
		self,
		on_change,         # Receiver of each ordered coalesced batch.
		interval_ms = 100  # Accumulation window in milliseconds.
	):
		if callable(on_change):
			if type(interval_ms) in (int, float):
				if isfinite(interval_ms) and interval_ms >= 0:
					self._on_change = on_change
					self._interval  = interval_ms / 1000
					self._queue     = SimpleQueue()
					self._wake      = Event()

					self._worker = Thread(
						target = self._run_worker_loop,
						name   = 'change-queue',
						daemon = True
					)
					self._worker.start()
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
		if isinstance(group, tuple) and group and group[0] is self._flush_marker:
			group[1].set()
		else:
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
		changes, group, _ = first
		changed           = self._copy_changes(changes)

		for _ in range(count):
			changes, origin, _ = self._queue.get_nowait()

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
		first = self._queue.get()
		while first is not self._stop_marker:
			if first[2]:
				self._wake.wait(self._interval)

			self._wake.clear()
			self._dispatch(first, self._queue.qsize())
			first = self._queue.get()

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Queue a change batch or full invalidation without visiting its IDs.
	# ----------------------------------------------------------------------
	def submit(
		self,
		changes,            # Native ID batch or full invalidation.
		group      = None,  # Equality-comparable coalescing group.
		accumulate = True   # Whether this batch starts an accumulation wait.
	):
		if changes is None or isinstance(changes, (dict, list, set, frozenset)):
			if changes is None or changes:
				self._queue.put((changes, group, accumulate))
		else:
			raise TypeError('changes must be a dict, list, set, frozenset or None')

	# Complete callbacks for all submissions preceding this ordered barrier.
	# ----------------------------------------------------------------------
	def flush(self):
		if current_thread() is not self._worker:
			if self._worker.is_alive():
				completed = Event()

				self._queue.put((None, (self._flush_marker, completed), False))
				self._wake.set()
				completed.wait()
			else:
				raise RuntimeError('ChangeQueue has stopped')
		else:
			raise RuntimeError('Cannot flush from the delivery worker')

	# Drain accepted work and join the worker after the owner quiesces submissions.
	# ----------------------------------------------------------------------
	def stop(self):
		if self._worker.is_alive():
			self.flush()
			self._queue.put(self._stop_marker)
			self._worker.join()
