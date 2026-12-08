# ==============================================================================
# TEST CHANGE QUEUE
# ==============================================================================
# PURPOSE:
# Verify real queued coalescing, delivery boundaries and independent workers.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Assertions about the public ChangeQueue contract.
# Delegates: Scheduling and merging to the real ChangeQueue worker.
# ==============================================================================

import logging
from concurrent.futures import ThreadPoolExecutor
from functools          import partial
from queue              import SimpleQueue
from threading          import Event, get_ident
from time               import monotonic
from unittest.mock      import patch

from almasi import a


class TestChangeQueue(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Hold one callback so each test can prepare a deterministic queued burst.
	# ----------------------------------------------------------------------
	@classmethod
	def _record(cls, received, entered, release, changes, group):
		if group == 'hold':
			entered.set()
			assert release.wait(5), 'ChangeQueue callback was not released'
		else:
			received.put((changes, group, get_ident()))

	# Create a real paused receiver without replacing queue or worker behavior.
	# ----------------------------------------------------------------------
	@classmethod
	def _start(cls):
		received = SimpleQueue()
		entered  = Event()
		release  = Event()

		queue = a.ChangeQueue(partial(cls._record, received, entered, release), interval_ms=0)
		queue.submit({0: 'changed'}, group='hold')
		assert entered.wait(5), 'ChangeQueue worker did not start'

		return queue, received, release

	# Capture a batch without adding another callback registration mechanism.
	# ----------------------------------------------------------------------
	@classmethod
	def _capture(cls, received, changes, group):
		received.put((changes, group))

	# Reject one group to verify that later queued work remains deliverable.
	# ----------------------------------------------------------------------
	@classmethod
	def _reject(cls, received, changes, group):
		if group != 'fail':
			received.put((changes, group))
		else:
			raise ValueError('Receiver rejected the batch')

	# Publish distinct IDs from several real producer threads.
	# ----------------------------------------------------------------------
	@classmethod
	def _submit_range(cls, queue, producer):
		for index in range(100):
			queue.submit({producer * 100 + index: 'changed'})

	# Publish from the receiver without extending the already captured burst.
	# ----------------------------------------------------------------------
	@classmethod
	def _resubmit(cls, received, changes, queue):
		received.put(changes)

		if 1 in changes:
			queue.submit({2: 'changed'}, group=queue)

	# Capture a self-stop rejection from the real delivery thread.
	# ----------------------------------------------------------------------
	@classmethod
	def _stop_from_receiver(cls, changes, group):
		queue, received = group

		try:
			queue.stop()
		except RuntimeError as error:
			received.put(error)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Combine repeated kinds and distinct IDs without mutating submitted input.
	# ----------------------------------------------------------------------
	@classmethod
	def test_coalescing(cls):
		queue, received, release = cls._start()
		first                   = {1: 'changed'}
		second                  = {1: 'changed', 2: 'added'}

		try:
			queue.submit(first)
			queue.submit(second)
			queue.submit({2: 'added'})
		finally:
			release.set()

		changes, group, thread = received.get(timeout=5)
		assert changes == {1: 'changed', 2: 'added'}
		assert group is None
		assert thread != get_ident()
		assert first == {1: 'changed'}
		assert second == {1: 'changed', 2: 'added'}
		assert received.empty()

	# Preserve each transition when one identity changes kind within a burst.
	# ----------------------------------------------------------------------
	@classmethod
	def test_conflicting_changes(cls):
		queue, received, release = cls._start()

		try:
			queue.submit({1: 'removed'})
			queue.submit({1: 'added'})
			queue.submit({1: 'changed'})
		finally:
			release.set()

		assert [received.get(timeout=5)[0] for _ in range(3)] == [
			{1: 'removed'},
			{1: 'added'},
			{1: 'changed'}
		]
		assert received.empty()

	# Merge adjacent equal groups without combining separated equal groups.
	# ----------------------------------------------------------------------
	@classmethod
	def test_group_order(cls):
		queue, received, release = cls._start()

		try:
			queue.submit({1: 'changed'}, group='one')
			queue.submit({2: 'changed'}, group='one')
			queue.submit({3: 'changed'}, group='two')
			queue.submit({4: 'changed'}, group='one')
		finally:
			release.set()

		assert [received.get(timeout=5)[:2] for _ in range(3)] == [
			({1: 'changed', 2: 'changed'}, 'one'),
			({3: 'changed'}, 'two'),
			({4: 'changed'}, 'one')
		]

	# Ignore empty submissions while preserving mixed integer and path IDs.
	# ----------------------------------------------------------------------
	@classmethod
	def test_empty_and_mixed_ids(cls):
		queue, received, release = cls._start()

		try:
			queue.submit({}, group='empty')
			queue.submit({0: 'changed', '/file': 'added'}, group=['opaque'])
		finally:
			release.set()

		assert received.get(timeout=5)[:2] == ({0: 'changed', '/file': 'added'}, ['opaque'])
		assert received.empty()

	# Give each Module instance its own worker and receiver.
	# ----------------------------------------------------------------------
	@classmethod
	def test_independent_instances(cls):
		first, first_received, first_release    = cls._start()
		second, second_received, second_release = cls._start()

		try:
			assert isinstance(first, a.Module)
			assert not isinstance(first, a.Singleton)
			assert first is not second
			first.submit({1: 'changed'})
			second.submit({2: 'changed'})
		finally:
			first_release.set()
			second_release.set()

		first_result  = first_received.get(timeout=5)
		second_result = second_received.get(timeout=5)

		assert first_result[0] == {1: 'changed'}
		assert second_result[0] == {2: 'changed'}
		assert first_result[2] != second_result[2]

	# Keep producers independent of a blocked receiver and retain every ID.
	# ----------------------------------------------------------------------
	@classmethod
	def test_concurrent_producers(cls):
		queue, received, release = cls._start()

		try:
			with ThreadPoolExecutor(max_workers=4) as executor:
				list(executor.map(partial(cls._submit_range, queue), range(4)))

			assert not release.is_set()
		finally:
			release.set()

		assert received.get(timeout=5)[0] == {identifier: 'changed' for identifier in range(400)}

	# Resume delivery after the worker has returned to its blocking idle wait.
	# ----------------------------------------------------------------------
	@classmethod
	def test_delivery_after_idle(cls):
		received = SimpleQueue()
		queue    = a.ChangeQueue(partial(cls._capture, received), interval_ms=0)

		queue.submit({1: 'changed'})
		assert received.get(timeout=5) == ({1: 'changed'}, None)
		queue.submit({2: 'changed'})
		assert received.get(timeout=5) == ({2: 'changed'}, None)

	# Apply the default 100 millisecond window after the first submission.
	# ----------------------------------------------------------------------
	@classmethod
	def test_default_window(cls):
		received = SimpleQueue()
		queue    = a.ChangeQueue(partial(cls._capture, received))
		started  = monotonic()

		queue.submit({1: 'changed'})
		assert received.get(timeout=5) == ({1: 'changed'}, None)
		assert monotonic() - started >= 0.09

	# Accept a custom millisecond window and keep receiver submissions ordered.
	# ----------------------------------------------------------------------
	@classmethod
	def test_custom_window_and_reentrancy(cls):
		received = SimpleQueue()
		queue    = a.ChangeQueue(partial(cls._resubmit, received), interval_ms=20)
		started  = monotonic()

		queue.submit({1: 'changed'}, group=queue)
		assert received.get(timeout=5) == {1: 'changed'}
		assert monotonic() - started >= 0.015
		assert received.get(timeout=5) == {2: 'changed'}

	# Log a rejected callback and continue delivering the next ordered group.
	# ----------------------------------------------------------------------
	@classmethod
	def test_receiver_failure(cls):
		received = SimpleQueue()
		queue    = a.ChangeQueue(partial(cls._reject, received), interval_ms=0)

		with patch.object(logging, 'exception') as logged:
			queue.submit({1: 'changed'}, group='fail')
			queue.submit({2: 'changed'}, group='next')
			assert received.get(timeout=5) == ({2: 'changed'}, 'next')
			assert logged.call_count == 1

	# Reject invalid construction before starting any delivery worker.
	# ----------------------------------------------------------------------
	@classmethod
	def test_invalid_arguments(cls):
		for interval in (-1, float('nan'), float('inf'), True, '100'):
			error = None

			try:
				a.ChangeQueue(print, interval_ms=interval)
			except (TypeError, ValueError) as caught:
				error = caught

			assert error is not None

		error = None

		try:
			a.ChangeQueue(None)
		except TypeError as caught:
			error = caught

		assert error is not None

		queue = a.ChangeQueue(print)

		for changes in (1, 'changed', object()):
			error = None

			try:
				queue.submit(changes)
			except TypeError as caught:
				error = caught

			assert error is not None

	# Merge native identifier batches off-thread and preserve submitted lists.
	# ----------------------------------------------------------------------
	@classmethod
	def test_identifier_batches(cls):
		queue, received, release = cls._start()
		identifiers             = [1, 1]

		try:
			queue.submit(identifiers)
			queue.submit({2})
			queue.submit(frozenset({3}))
			queue.submit([])
			queue.submit(set())
		finally:
			release.set()

		changes, group, thread = received.get(timeout=5)
		assert changes == frozenset({1, 2, 3})
		assert isinstance(changes, frozenset)
		assert identifiers == [1, 1]
		assert group is None
		assert thread != get_ident()
		assert received.empty()

	# Keep full invalidation dominant only within its adjacent origin group.
	# ----------------------------------------------------------------------
	@classmethod
	def test_full_invalidation(cls):
		queue, received, release = cls._start()

		try:
			queue.submit([1], group=True)
			queue.submit(None, group=True)
			queue.submit([2], group=True)
			queue.submit({3}, group=False)
			queue.submit(None, group=True)
		finally:
			release.set()

		assert [received.get(timeout=5)[:2] for _ in range(3)] == [
			(None, True),
			(frozenset({3}), False),
			(None, True)
		]

	# Keep dictionary and identifier representations in separate ordered batches.
	# ----------------------------------------------------------------------
	@classmethod
	def test_representation_boundaries(cls):
		queue, received, release = cls._start()

		try:
			queue.submit({1: 'changed'})
			queue.submit([2])
			queue.submit({3: 'added'})
		finally:
			release.set()

		assert [received.get(timeout=5)[0] for _ in range(3)] == [
			{1: 'changed'},
			frozenset({2}),
			{3: 'added'}
		]

	# Interrupt a long accumulation window and deliver all earlier groups.
	# ----------------------------------------------------------------------
	@classmethod
	def test_flush(cls):
		received = SimpleQueue()
		queue    = a.ChangeQueue(partial(cls._capture, received), interval_ms=2000)
		started  = monotonic()

		queue.submit([1, 1], group='one')
		queue.submit([2], group='two')
		queue.flush()

		assert monotonic() - started < 1.5
		assert received.get_nowait() == (frozenset({1}), 'one')
		assert received.get_nowait() == (frozenset({2}), 'two')
		assert received.empty()

		queue.submit([3])
		queue.flush()

		assert received.get_nowait() == (frozenset({3}), None)

	# Complete concurrent barriers without dropping any earlier submissions.
	# ----------------------------------------------------------------------
	@classmethod
	def test_concurrent_flush(cls):
		received = SimpleQueue()
		queue    = a.ChangeQueue(partial(cls._capture, received))

		with ThreadPoolExecutor(max_workers=4) as executor:
			list(executor.map(partial(cls._submit_range, queue), range(4)))
			futures = [executor.submit(queue.flush) for _ in range(4)]

			for future in futures:
				future.result(timeout=5)

		identifiers = set()

		while not received.empty():
			changes, group = received.get_nowait()
			identifiers.update(changes)

		assert identifiers == set(range(400))

	# Complete an empty barrier without delivering a synthetic change.
	# ----------------------------------------------------------------------
	@classmethod
	def test_empty_flush(cls):
		received = SimpleQueue()
		queue    = a.ChangeQueue(partial(cls._capture, received), interval_ms=1000)

		queue.flush()
		queue.flush()

		assert received.empty()

	# Deliver a ready batch without opening another accumulation window.
	# ----------------------------------------------------------------------
	@classmethod
	def test_without_accumulation(cls):
		received = SimpleQueue()
		queue    = a.ChangeQueue(partial(cls._capture, received), interval_ms=2000)

		queue.submit([1], accumulate=False)

		assert received.get(timeout=1) == (frozenset({1}), None)

	# Preserve merging and group order when the first batch skips the wait.
	# ----------------------------------------------------------------------
	@classmethod
	def test_mixed_accumulation(cls):
		queue, received, release = cls._start()

		try:
			queue.submit([1], group='ready', accumulate=False)
			queue.submit([2], group='ready')
			queue.submit([3], group='new')
			queue.submit([4], group='ready', accumulate=False)
		finally:
			release.set()

		assert [received.get(timeout=5)[:2] for _ in range(3)] == [
			(frozenset({1, 2}), 'ready'),
			(frozenset({3}), 'new'),
			(frozenset({4}), 'ready')
		]

	# Preserve the accumulation window when a ready batch follows a new batch.
	# ----------------------------------------------------------------------
	@classmethod
	def test_accumulation_first(cls):
		received = SimpleQueue()
		queue    = a.ChangeQueue(partial(cls._capture, received))
		started  = monotonic()

		queue.submit([1], group='new')
		queue.submit([2], group='ready', accumulate=False)

		assert received.get(timeout=5) == (frozenset({1}), 'new')
		assert monotonic() - started >= 0.09
		assert received.get(timeout=5) == (frozenset({2}), 'ready')

	# Drain accepted work in order, terminate the actual worker and allow repeat stop.
	# ----------------------------------------------------------------------
	@classmethod
	def test_stop(cls):
		received = SimpleQueue()
		queue    = a.ChangeQueue(partial(cls._capture, received), interval_ms=2000)
		started  = monotonic()

		queue.submit([1, 1], group='one')
		queue.submit([2], group='two')
		queue.stop()

		assert monotonic() - started < 1.5
		assert received.get_nowait() == (frozenset({1}), 'one')
		assert received.get_nowait() == (frozenset({2}), 'two')
		assert received.empty()
		assert not queue._worker.is_alive()
		queue.stop()

		error = None
		try:
			queue.flush()
		except RuntimeError as caught:
			error = caught

		assert error is not None

	# Terminate an idle worker without emitting a synthetic callback.
	# ----------------------------------------------------------------------
	@classmethod
	def test_stop_idle(cls):
		received = SimpleQueue()
		queue    = a.ChangeQueue(partial(cls._capture, received))

		queue.stop()

		assert not queue._worker.is_alive()
		assert received.empty()

	# Reject self-join on the receiver thread without stopping later delivery.
	# ----------------------------------------------------------------------
	@classmethod
	def test_stop_from_receiver(cls):
		received = SimpleQueue()
		queue    = a.ChangeQueue(cls._stop_from_receiver, interval_ms=0)

		queue.submit([1], group=(queue, received))
		queue.flush()
		queue.stop()

		assert isinstance(received.get_nowait(), RuntimeError)
		assert received.empty()
		assert not queue._worker.is_alive()
