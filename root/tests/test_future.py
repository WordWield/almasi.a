# ==============================================================================
# TEST FUTURE
# ==============================================================================
# PURPOSE:
# Verify completion waiting independently of result cancellation.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Cross-thread execution and completion assertions.
# Delegates: Scheduling and result publication to Core.
# ==============================================================================

import asyncio

from threading import Barrier, Event, Thread as NativeThread

from almasi import a


class TestFuture(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Keep execution alive in asynchronous cleanup until the test releases it.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _hold(entered, cleaning, release, cleaned):
		try:
			entered.set()
			await asyncio.Future()
		finally:
			cleaning.set()
			await release
			cleaned.set()

	# Exercise normal and cancelled result handles alongside native tasks.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _partition():
		ready   = a.Future()
		pending = a.Future()
		native  = asyncio.get_running_loop().create_future()

		assert a.await_all is a.Future.await_all
		assert a.await_first is a.Future.await_first
		ready.set_result(7)
		done, remaining = await a.await_first(ready, ready, pending, native)
		assert done == {ready}
		assert remaining == {pending, native}
		assert not pending.done() and not native.done()

		pending.set_exception(ValueError('failure'))
		native.cancel()
		done, remaining = await a.Future.await_all(ready, pending, native)
		assert done == {ready, pending, native}
		assert not remaining
		assert ready.result() == 7
		assert isinstance(pending.exception(), ValueError)
		assert native.cancelled()
		assert await a.await_all() == (set(), set())
		assert await a.await_first() == (set(), set())

	# Cancel the observer without cancelling its source execution.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _cancel_waiter():
		future = a.Future()
		waiter = asyncio.create_task(a.await_all(future))
		await asyncio.sleep(0)
		waiter.cancel()

		await asyncio.gather(waiter, return_exceptions=True)
		assert waiter.cancelled()
		assert not future.done()

		future.set_result(9)
		assert await future == 9
		assert await a.await_all(future) == ({future}, set())

	# Hold synchronous work after cancellation until its owner releases it.
	# ----------------------------------------------------------------------
	@staticmethod
	def _block(entered, release):
		entered.set()
		assert release.wait(5)
		return 42

	# Verify the observer sees actual cleanup, not immediate result cancellation.
	# ----------------------------------------------------------------------
	@classmethod
	async def _cleanup(cls, thread):
		entered  = Event()
		cleaning = Event()
		cleaned  = Event()
		release  = a.Future()
		future   = thread.run(cls._hold, entered, cleaning, release, cleaned)

		try:
			assert await asyncio.to_thread(entered.wait, 5)
			assert future.cancel()
			assert future.done() and future.cancelled()
			assert await asyncio.to_thread(cleaning.wait, 5)

			waiter = asyncio.create_task(a.await_all(future))
			await asyncio.sleep(0)
			assert not waiter.done()
			assert not cleaned.is_set()

			release.set_result(None)
			assert await asyncio.wait_for(waiter, 5) == ({future}, set())
			assert cleaned.is_set()
		finally:
			if not release.done():
				release.set_result(None)

	# Verify result cancellation during noninterruptible synchronous execution.
	# ----------------------------------------------------------------------
	@classmethod
	async def _sync(cls, thread):
		entered = Event()
		release = Event()
		future  = thread.run(cls._block, entered, release)

		try:
			assert await asyncio.to_thread(entered.wait, 5)
			assert future.cancel()

			waiter = asyncio.create_task(a.await_all(future))
			await asyncio.sleep(0)
			assert not waiter.done()

			release.set()
			assert await asyncio.wait_for(waiter, 5) == ({future}, set())
		finally:
			release.set()

	# Observe cancellation before the destination starts without executing it.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _queued():
		thread = a.Thread()
		called = Event()
		future = thread.run(called.set)
		assert future.cancel()

		waiter = asyncio.create_task(a.await_all(future))
		await asyncio.sleep(0)
		assert not waiter.done()

		thread.start()
		try:
			assert await asyncio.wait_for(waiter, 5) == ({future}, set())
			assert not called.is_set()
		finally:
			thread.stop()

	# Observe completion of delayed work after Thread shutdown.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _shutdown(thread):
		future = thread.run(pow, 2, 3, delay=60)
		await asyncio.to_thread(thread.stop)
		assert future.cancelled()
		assert await asyncio.wait_for(a.await_all(future), 5) == ({future}, set())

	# Register and release an observer concurrently with another event loop.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _observe_race(future, barrier):
		barrier.wait(timeout=5)
		assert await asyncio.wait_for(a.await_all(future), 5) == ({future}, set())

	# Exercise concurrent registration, cancellation and completion repeatedly.
	# ----------------------------------------------------------------------
	@classmethod
	def _run_observer(cls, future, barrier, errors):
		try:
			asyncio.run(cls._observe_race(future, barrier))
		except BaseException as error:
			errors.append(error)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Observe both waiting modes and native terminal states.
	# ----------------------------------------------------------------------
	@classmethod
	def test_partition(
		cls
	):
		asyncio.run(cls._partition())
		asyncio.run(cls._cancel_waiter())

	# Preserve the lifetime of cancelled async and synchronous executions.
	# ----------------------------------------------------------------------
	@classmethod
	def test_execution(
		cls
	):
		thread = a.Thread()
		thread.start()

		try:
			asyncio.run(cls._cleanup(thread))
			asyncio.run(cls._sync(thread))
		finally:
			thread.stop()

	# Preserve completion of pre-start and delayed cancelled operations.
	# ----------------------------------------------------------------------
	@classmethod
	def test_shutdown(
		cls
	):
		asyncio.run(cls._queued())
		thread = a.Thread()
		thread.start()

		try:
			asyncio.run(cls._shutdown(thread))
		finally:
			thread.stop()

	# Ensure a completion notification cannot be lost when publication races registration.
	# ----------------------------------------------------------------------
	@classmethod
	def test_observer_race(
		cls
	):
		thread = a.Thread()
		thread.start()

		try:
			for _ in range(100):
				entered = Event()
				release = Event()
				barrier = Barrier(3)
				errors  = []
				future  = thread.run(cls._block, entered, release)

				try:
					assert entered.wait(5)
					assert future.cancel()
					observers = [NativeThread(target=cls._run_observer, args=(future, barrier, errors)) for _ in range(2)]

					for observer in observers:
						observer.start()

					barrier.wait(timeout=5)
				finally:
					release.set()

				for observer in observers:
					observer.join(timeout=6)
					assert not observer.is_alive()

				assert not errors
		finally:
			thread.stop()
