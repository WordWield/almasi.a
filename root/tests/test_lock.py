# ==============================================================================
# TEST LOCK
# ==============================================================================
# PURPOSE:
# Verify mixed ownership, cancellation and mutual exclusion.
# ==============================================================================

import asyncio

from threading import Event, Thread as NativeThread

from almasi import a


class TestLock(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Exercise an async critical section while retaining its owner.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _hold(lock, entered, release):
		async with lock:
			entered.set_result(None)
			await release.aget_result()

	# Record entry only after actual acquisition.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _enter(lock, entries):
		async with lock:
			entries.append(1)
			await asyncio.sleep(0)
			entries.append(2)

	# Verify cancellation before release and after notification before resumption.
	# ----------------------------------------------------------------------
	@classmethod
	async def _cancel_waiters(cls):
		for release_first in (False, True):
			lock    = a.Lock()
			entries = []

			async with lock:
				waiter = asyncio.create_task(cls._enter(lock, entries))
				await asyncio.sleep(0)
				assert not entries

				if not release_first:
					waiter.cancel()
					await asyncio.gather(waiter, return_exceptions=True)

			if release_first:
				waiter.cancel()
				await asyncio.gather(waiter, return_exceptions=True)

			assert waiter.cancelled()
			assert not entries

			async with lock:
				entries.append(3)

			assert entries == [3]

	# Verify the synchronous event-loop fast path and reject blocking acquisition.
	# ----------------------------------------------------------------------
	@classmethod
	async def _mixed(cls):
		lock    = a.Lock()
		entered = a.Future()
		release = a.Future()

		with lock:
			try:
				async with lock:
					assert False, 'Recursive async acquisition succeeded'
			except RuntimeError:
				assert True

		holder = asyncio.create_task(cls._hold(lock, entered, release))
		await entered.aget_result(timeout=5)

		try:
			with lock:
				assert False, 'Blocking acquisition entered a held lock'
		except RuntimeError:
			assert True
		finally:
			release.set_result(None)

		await holder

	# Verify a cancelled holder releases the context.
	# ----------------------------------------------------------------------
	@classmethod
	async def _cancel_holder(cls):
		lock    = a.Lock()
		entered = a.Future()
		release = a.Future()
		holder  = asyncio.create_task(cls._hold(lock, entered, release))
		await entered.aget_result(timeout=5)
		holder.cancel()
		await asyncio.gather(holder, return_exceptions=True)
		assert holder.cancelled()

		async with lock:
			assert True

	# Block synchronous work until the same cross-thread Lock is released.
	# ----------------------------------------------------------------------
	@staticmethod
	def _sync_enter(lock, entered, release):
		with lock:
			entered.set()
			assert release.wait(5)

	# Count entries with an explicit yielding critical section.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _increment(lock, state):
		for _ in range(100):
			async with lock:
				value = state[0]
				await asyncio.sleep(0)
				state[0] = value + 1

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Preserve the lock after both cancellation races.
	# ----------------------------------------------------------------------
	@classmethod
	def test_waiter_cancellation(cls):
		asyncio.run(asyncio.wait_for(cls._cancel_waiters(), 10))

	# Reject recursion and blocking on the owning event loop.
	# ----------------------------------------------------------------------
	@classmethod
	def test_mixed_modes(cls):
		asyncio.run(asyncio.wait_for(cls._mixed(), 10))

	# Release ownership when a holder is cancelled.
	# ----------------------------------------------------------------------
	@classmethod
	def test_holder_cancellation(cls):
		asyncio.run(asyncio.wait_for(cls._cancel_holder(), 10))

	# Reject non-owner release and preserve ownership after an exception.
	# ----------------------------------------------------------------------
	@classmethod
	def test_ownership(cls):
		lock = a.Lock()
		try:
			with lock:
				try:
					with lock:
						assert False, 'Recursive acquisition succeeded'
				except RuntimeError:
					assert True

				raise ValueError('critical section failed')
		except ValueError:
			assert True

		try:
			lock.__exit__(None, None, None)
		except RuntimeError:
			assert True
		else:
			assert False, 'Released an unowned lock'

		with lock:
			assert True

	# Verify synchronous and asynchronous owners cannot overlap across threads.
	# ----------------------------------------------------------------------
	@classmethod
	def test_cross_thread(cls):
		lock    = a.Lock()
		entered = Event()
		release = Event()
		native  = NativeThread(target=cls._sync_enter, args=(lock, entered, release))
		worker  = a.Thread()
		worker.start()
		native.start()

		try:
			assert entered.wait(5)
			entries = []
			future  = worker.run(cls._enter, lock, entries)

			try:
				future.get_result(timeout=0.05)
			except TimeoutError:
				assert not entries
			else:
				assert False, 'Concurrent owner entered'
			finally:
				release.set()

			future.get_result(timeout=5)
			assert entries == [1, 2]
		finally:
			release.set()
			native.join(5)
			worker.stop()

	# Exercise competing event loops with one shared state.
	# ----------------------------------------------------------------------
	@classmethod
	def test_contention(cls):
		lock    = a.Lock()
		state   = [0]
		workers = [a.Thread(), a.Thread()]

		for worker in workers:
			worker.start()

		try:
			futures = [worker.run(cls._increment, lock, state) for worker in workers for _ in range(3)]
			for future in futures:
				future.get_result(timeout=10)

			assert state == [600]
		finally:
			for worker in workers:
				worker.stop()
