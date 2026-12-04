# ==============================================================================
# TEST THREAD
# ==============================================================================
# PURPOSE:
# Verify unified operation execution and cancellation on real OS threads.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Execution and lifecycle assertions.
# Delegates: Scheduling and completion to Core.
# ==============================================================================

import asyncio

from functools import partial
from threading import Event, Thread as NativeThread, get_ident, main_thread
from time      import monotonic

from almasi import a


class TestThread(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Return the execution identity from an asynchronous operation.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _identify():
		await asyncio.sleep(0)
		return get_ident()

	# Exercise both operation forms from inside the destination.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _inside(thread):
		identity    = get_ident()
		destination = await thread.run(get_ident)
		assert await thread.run(TestThread._identify) == destination
		return identity

	# Prove cancellation completes asynchronous cleanup before shutdown returns.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _wait(entered, cleaned, cleaning=None):
		try:
			entered.set()
			await asyncio.sleep(60)
		finally:
			if cleaning is not None:
				cleaning.set()

			await asyncio.sleep(0.01)
			cleaned.set()

	# Retain event-loop failures so cancellation races cannot pass silently.
	# ----------------------------------------------------------------------
	@staticmethod
	def _record_error(errors, loop, context):
		errors.append(context)

	# Observe asynchronous callback failures through the native loop contract.
	# ----------------------------------------------------------------------
	@staticmethod
	def _capture_errors(errors):
		asyncio.get_running_loop().set_exception_handler(partial(TestThread._record_error, errors))

	# Keep a synchronous operation active while its caller cancels the result.
	# ----------------------------------------------------------------------
	@staticmethod
	def _block(entered, released):
		entered.set()
		assert released.wait(5)
		return 42

	# Run an adopted destination while preserving its native thread identity.
	# ----------------------------------------------------------------------
	@staticmethod
	def _adopt(destinations, entered, returned):
		thread = a.Thread.get_current()
		assert thread is a.Thread.get_current()
		destinations.append(thread)
		thread.run(entered.set)
		thread.start()
		returned.set()

	# Cancel an operation locally and await its uninterrupted cleanup.
	# ----------------------------------------------------------------------
	@classmethod
	async def _cancel_inside(cls, thread):
		entered = asyncio.Event()
		cleaned = asyncio.Event()
		future  = thread.run(cls._wait, entered, cleaned)
		await entered.wait()
		assert future.cancel()
		await cleaned.wait()
		assert future.cancelled()

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Resolve current destinations without creating another OS thread.
	# ----------------------------------------------------------------------
	@classmethod
	def test_current(
		cls
	):
		assert a.Thread.get_current() is a.Thread.get_main()
		thread = a.Thread()
		thread.start()

		try:
			assert thread.run(a.Thread.get_current).result(timeout=5) is thread
		finally:
			thread.stop()

	# Serve and stop an existing Python thread through its canonical wrapper.
	# ----------------------------------------------------------------------
	@classmethod
	def test_adopted(
		cls
	):
		destinations = []
		entered      = Event()
		returned     = Event()
		native       = NativeThread(target=cls._adopt, args=(destinations, entered, returned))
		native.start()

		assert entered.wait(5)
		thread = destinations[0]
		try:
			assert thread.run(get_ident).result(timeout=5) == native.ident
			assert thread.run(a.Thread.get_current).result(timeout=5) is thread
		finally:
			thread.stop()
			native.join(timeout=5)

		assert returned.is_set()
		assert not native.is_alive()

	# Exercise sync and async operations across independent event loops.
	# ----------------------------------------------------------------------
	@classmethod
	def test_execution(
		cls
	):
		first  = a.Thread()
		second = a.Thread()
		first.start()
		second.start()

		try:
			left  = first.run(get_ident).result(timeout=5)
			right = second.run(get_ident).result(timeout=5)
			assert left != right
			assert left != get_ident()
			assert first.run(cls._identify).result(timeout=5) == left
			assert second.run(cls._inside, second).result(timeout=5) == right
			assert first.run(cls._inside, second).result(timeout=5) == left
		finally:
			first.stop()
			second.stop()

	# Preserve deadlines, arguments and exceptions across the thread boundary.
	# ----------------------------------------------------------------------
	@classmethod
	def test_results(
		cls
	):
		thread = a.Thread()
		thread.start()

		try:
			assert thread.run(pow, 2, exp=3).result(timeout=5) == 8
			start = monotonic()
			assert thread.run(monotonic, delay=0.03).result(timeout=5) >= start + 0.025

			try:
				thread.run(int, 'invalid').result(timeout=5)
			except ValueError:
				assert True
			else:
				assert False, 'Operation exception was not propagated'
		finally:
			thread.stop()

	# Cancel delayed and active operations and wait for cleanup.
	# ----------------------------------------------------------------------
	@classmethod
	def test_shutdown(
		cls
	):
		thread  = a.Thread()
		entered = Event()
		cleaned = Event()
		called  = Event()
		thread.start()

		try:
			cancelled = thread.run(called.set, delay=60)
			assert cancelled.cancel()
			pending = thread.run(called.set, delay=60)
			active  = thread.run(cls._wait, entered, cleaned)
			assert entered.wait(5)
		finally:
			thread.stop()

		assert active.cancelled()
		assert pending.cancelled()
		assert cancelled.cancelled()
		assert cleaned.is_set()
		assert not called.is_set()

	# Cancel an active operation while allowing its cleanup to finish.
	# ----------------------------------------------------------------------
	@classmethod
	def test_cancel(
		cls
	):
		thread  = a.Thread()
		entered = Event()
		cleaned = Event()
		thread.start()

		try:
			thread.run(cls._cancel_inside, thread).result(timeout=5)
			future = thread.run(cls._wait, entered, cleaned)
			assert entered.wait(5)
			assert future.cancel()
			assert future.done()
			assert cleaned.wait(5)
			assert future.cancelled()
		finally:
			thread.stop()

	# Do not interrupt an already running cancellation cleanup during shutdown.
	# ----------------------------------------------------------------------
	@classmethod
	def test_stop_during_cleanup(
		cls
	):
		thread   = a.Thread()
		entered  = Event()
		cleaning = Event()
		cleaned  = Event()
		thread.start()

		try:
			future = thread.run(cls._wait, entered, cleaned, cleaning)
			assert entered.wait(5)
			assert future.cancel()
			assert cleaning.wait(5)
		finally:
			thread.stop()

		assert cleaned.is_set()
		assert future.cancelled()

	# Preserve accepted work and cancellation before the worker starts.
	# ----------------------------------------------------------------------
	@classmethod
	def test_before_start(
		cls
	):
		thread     = a.Thread()
		called     = Event()
		future     = thread.run(pow, 2, 3)
		cancelled  = thread.run(called.set)
		cancellers = [NativeThread(target=cancelled.cancel) for _ in range(4)]
		for caller in cancellers:
			caller.start()
		for caller in cancellers:
			caller.join()

		assert cancelled.done()
		thread.start()

		try:
			assert future.result(timeout=5) == 8
			assert cancelled.cancelled()
			assert not called.is_set()
		finally:
			thread.stop()

	# Preserve cancellation when an executing synchronous operation returns.
	# ----------------------------------------------------------------------
	@classmethod
	def test_cancel_during_execution(
		cls
	):
		thread   = a.Thread()
		entered  = Event()
		released = Event()
		errors   = []
		thread.start()

		try:
			thread.run(cls._capture_errors, errors).result(timeout=5)
			future = thread.run(cls._block, entered, released)
			assert entered.wait(5)
			assert future.cancel()
			released.set()
			assert thread.run(pow, 2, 3).result(timeout=5) == 8
			assert future.cancelled()
			assert not errors
		finally:
			released.set()
			thread.stop()

	# Cancel a returned native Future without assuming every awaitable is a Task.
	# ----------------------------------------------------------------------
	@classmethod
	def test_native_future(
		cls
	):
		thread = a.Thread()
		thread.start()

		try:
			pending = thread.run(asyncio.Future)
			assert thread.run(pow, 2, 3).result(timeout=5) == 8
		finally:
			thread.stop()

		assert pending.cancelled()

	# Execute on the real main OS thread and preserve its identity.
	# ----------------------------------------------------------------------
	@classmethod
	def test_main(
		cls
	):
		thread  = a.Thread.get_main()
		stopper = NativeThread(target=thread.stop)
		assert thread is a.Thread.get_main()

		try:
			a.Thread(main_thread())
		except ValueError:
			assert True
		else:
			assert False, 'A second main Thread was created'

		thread.run(stopper.start)
		thread.start()
		stopper.join(timeout=5)
		assert not stopper.is_alive()
