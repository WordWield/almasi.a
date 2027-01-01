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
import sys

from concurrent.futures import ThreadPoolExecutor
from functools          import partial
from threading          import Event, Thread as NativeThread, get_ident, main_thread, current_thread
from subprocess         import run
from time               import monotonic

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
		destination = await thread.run(get_ident).aget_result()
		assert await thread.run(TestThread._identify).aget_result() == destination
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
		await future.acancel()
		await cleaned.wait()
		assert future.status == a.Future.CANCELLED

	# Exercise admission from inside the destination after requesting shutdown.
	# ----------------------------------------------------------------------
	@staticmethod
	def _submit_after_stop(thread, operation):
		thread.stop()

		return thread.run(operation)

	# Observe a cancelled admission without starting its operation.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _observe_cancelled_admission(future):
		done, pending = await a.await_all(future)
		assert done == {future} and not pending

		try:
			await future.aget_result()
		except asyncio.CancelledError:
			assert future.status == a.Future.CANCELLED
		else:
			assert False, 'Cancelled admission produced a value'

	# Return the native thread and reserved keywords without changing their meaning.
	# ----------------------------------------------------------------------
	@staticmethod
	def _thread_arguments(value, *, delay, method):
		return current_thread(), value, delay, method

	# Keep async cleanup suspended until the caller has requested cancellation twice.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _hold_thread(entered, cleaning, release):
		try:
			entered.set_result(current_thread())
			await asyncio.Future()
		finally:
			cleaning.set_result(None)
			await release.aget_result()

	# Keep synchronous work active until its caller permits real termination.
	# ----------------------------------------------------------------------
	@staticmethod
	def _hold_sync_thread(entered, release):
		entered.set_result(current_thread())
		assert release.wait(5)
		return 42

	# Verify one-shot execution, forwarding, outcomes and actual worker retirement.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_run_in_thread(cls):
		assert a.run_in_thread == a.Thread.run_in_thread
		worker, value, delay, method = await a.run_in_thread(cls._thread_arguments, 7, delay=8, method=9)
		assert (value, delay, method) == (7, 8, 9)
		assert worker is not current_thread() and not worker.is_alive()
		assert await a.run_in_thread(cls._identify) != get_ident()

		try:
			await a.run_in_thread(int, 'invalid')
		except ValueError:
			assert True
		else:
			assert False, 'Operation failure was not propagated'

		entered  = a.Future()
		cleaning = a.Future()
		release  = a.Future()
		task     = asyncio.create_task(a.run_in_thread(cls._hold_thread, entered, cleaning, release))

		try:
			worker = await entered.aget_result(timeout=5)
			task.cancel()
			await cleaning.aget_result(timeout=5)
			task.cancel()
			await asyncio.sleep(0)
			assert not task.done() and worker.is_alive()
		finally:
			release.set_result(None)

		try:
			await task
		except asyncio.CancelledError:
			assert not worker.is_alive()
		else:
			assert False, 'Caller cancellation was lost'

		entered = a.Future()
		release = Event()
		task    = asyncio.create_task(a.run_in_thread(cls._hold_sync_thread, entered, release))

		try:
			worker = await entered.aget_result(timeout=5)
			task.cancel()
			await asyncio.sleep(0)
			task.cancel()
			await asyncio.sleep(0)
			assert not task.done() and worker.is_alive()
		finally:
			release.set()

		try:
			await task
		except asyncio.CancelledError:
			assert not worker.is_alive()
		else:
			assert False, 'Synchronous worker was abandoned'

	# Verify that a pause suspends only its current execution and preserves identity.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_sleep(cls):
		assert a.sleep is asyncio.sleep
		identity = a.Future.get_current()
		thread   = a.Thread.get_current()
		peer     = thread.run(get_ident)
		started  = monotonic()

		assert await a.sleep(0.02) is None
		assert monotonic() >= started + 0.02
		assert peer.is_done() and await peer.aget_result() == get_ident()
		assert a.Future.get_current() is identity
		assert a.Thread.get_current() is thread

		ready = asyncio.Event()
		task  = asyncio.create_task(a.sleep(60))
		asyncio.get_running_loop().call_soon(ready.set)
		await a.sleep(0)
		assert ready.is_set() and not task.done()
		task.cancel()

		try:
			await task
		except asyncio.CancelledError:
			assert task.cancelled()
		else:
			assert False, 'Sleep must propagate cancellation'

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Verify the direct alias in both a native loop and an owned Core Thread.
	# ----------------------------------------------------------------------
	@classmethod
	def test_sleep(cls):
		asyncio.run(cls._verify_sleep())
		worker = a.Thread()
		worker.start()

		try:
			worker.run(cls._verify_sleep).get_result(timeout=5)
		finally:
			worker.stop()


	# Verify temporary worker execution and cancellation on actual OS threads.
	# ----------------------------------------------------------------------
	@classmethod
	def test_run_in_thread(cls):
		asyncio.run(cls._verify_run_in_thread())


	# Resolve current destinations without creating another OS thread.
	# ----------------------------------------------------------------------
	@classmethod
	def test_current(cls):
		assert a.Thread.get_current() is a.Thread.get_main()
		thread = a.Thread()
		thread.start()

		try:
			assert thread.run(a.Thread.get_current).get_result(timeout=5) is thread
		finally:
			thread.stop()

	# Preserve explicit worker shutdown while allowing daemon-only process exit.
	# ----------------------------------------------------------------------
	@classmethod
	def test_daemon(cls):
		for daemon in (False, True):
			thread  = a.Thread(daemon=daemon)
			entered = Event()
			cleaned = Event()
			thread.start()

			try:
				assert thread.run(current_thread).get_result(timeout=5).daemon is daemon
				active = thread.run(cls._wait, entered, cleaned)
				assert entered.wait(5)
			finally:
				thread.stop()

			assert cleaned.is_set()
			assert active.status == a.Future.CANCELLED

		completed = run([sys.executable, '-c', '''
from almasi import a

worker = a.Thread(daemon=True)
worker.start()
assert worker.run(pow, 2, 3).get_result(timeout=5) == 8
'''], capture_output=True, text=True, timeout=15)

		assert completed.returncode == 0, completed.stderr

	# Serve and stop an existing Python thread through its canonical wrapper.
	# ----------------------------------------------------------------------
	@classmethod
	def test_adopted(cls):
		destinations = []
		entered      = Event()
		returned     = Event()
		native       = NativeThread(target=cls._adopt, args=(destinations, entered, returned))
		native.start()

		assert entered.wait(5)
		thread = destinations[0]
		try:
			assert thread.run(get_ident).get_result(timeout=5) == native.ident
			assert thread.run(a.Thread.get_current).get_result(timeout=5) is thread
		finally:
			thread.stop()
			native.join(timeout=5)

		assert returned.is_set()
		assert not native.is_alive()

	# Admit an unmanaged synchronous callback even while the admission lock is held.
	# ----------------------------------------------------------------------
	@classmethod
	def test_defer(cls):
		worker_thread = a.Thread()
		called = Event()
		try:
			worker_thread.defer(called.set)
		except RuntimeError:
			assert not called.is_set()
		else:
			assert False, 'Cannot defer before startup'

		worker_thread.start()
		try:
			with worker_thread._lock:
				assert worker_thread.defer(called.set) is None
				assert called.wait(5)
		finally:
			worker_thread.stop()

		try:
			worker_thread.defer(called.clear)
		except RuntimeError:
			assert called.is_set()
		else:
			assert False, 'Cannot defer after shutdown'

	# Exercise sync and async operations across independent event loops.
	# ----------------------------------------------------------------------
	@classmethod
	def test_execution(cls):
		first  = a.Thread()
		second = a.Thread()
		first.start()
		second.start()

		try:
			left  = first.run(get_ident).get_result(timeout=5)
			right = second.run(get_ident).get_result(timeout=5)
			assert left != right
			assert left != get_ident()
			assert first.run(cls._identify).get_result(timeout=5) == left
			assert second.run(cls._inside, second).get_result(timeout=5) == right
			assert first.run(cls._inside, second).get_result(timeout=5) == left
		finally:
			first.stop()
			second.stop()

	# Preserve deadlines, arguments and exceptions across the thread boundary.
	# ----------------------------------------------------------------------
	@classmethod
	def test_results(cls):
		thread = a.Thread()
		thread.start()

		try:
			assert thread.run(pow, 2, exp=3).get_result(timeout=5) == 8
			start = monotonic()
			assert thread.run(monotonic, delay=0.03).get_result(timeout=5) >= start + 0.025

			try:
				thread.run(int, 'invalid').get_result(timeout=5)
			except ValueError:
				assert True
			else:
				assert False, 'Operation exception was not propagated'
		finally:
			thread.stop()

	# Cancel delayed and active operations and wait for cleanup.
	# ----------------------------------------------------------------------
	@classmethod
	def test_shutdown(cls):
		thread  = a.Thread()
		entered = Event()
		cleaned = Event()
		called  = Event()
		thread.start()

		try:
			cancelled = thread.run(called.set, delay=60)
			assert cancelled.cancel() is None
			pending = thread.run(called.set, delay=60)
			active  = thread.run(cls._wait, entered, cleaned)
			assert entered.wait(5)
		finally:
			thread.stop()

		assert active.status == a.Future.CANCELLED
		assert pending.status == a.Future.CANCELLED
		assert cancelled.status == a.Future.CANCELLED
		assert cleaned.is_set()
		assert not called.is_set()

	# Express unavailable execution as cancellation on both sides of shutdown.
	# ----------------------------------------------------------------------
	@classmethod
	def test_shutdown_admission(cls):
		thread  = a.Thread()
		called  = Event()
		pending = thread.run(called.set, delay=60)
		thread.start()

		try:
			inside = thread.run(cls._submit_after_stop, thread, called.set).get_result(timeout=5)
		finally:
			thread.stop()

		outside = thread.run(called.set)
		assert not called.is_set()

		for future in (pending, inside, outside):
			assert future.is_done() and future.status == a.Future.CANCELLED
			future.set_result(42)
			future.cancel()
			try:
				future.get_result(timeout=0)
			except asyncio.CancelledError:
				assert future.status == a.Future.CANCELLED
			else:
				assert False, 'Cancelled admission produced a value'

			asyncio.run(cls._observe_cancelled_admission(future))

		for operation, delay, error_type in ((None, 0, TypeError), (bool, -1, ValueError)):
			try:
				thread.run(operation, delay=delay)
			except error_type:
				assert True
			else:
				assert False, 'Invalid admission succeeded'

		try:
			thread.start()
		except RuntimeError:
			assert not called.is_set()
		else:
			assert False, 'Stopped Thread restarted'

	# Cancel an active operation while allowing its cleanup to finish.
	# ----------------------------------------------------------------------
	@classmethod
	def test_cancel(cls):
		thread  = a.Thread()
		entered = Event()
		cleaned = Event()
		thread.start()

		try:
			thread.run(cls._cancel_inside, thread).get_result(timeout=5)
			future = thread.run(cls._wait, entered, cleaned)
			assert entered.wait(5)
			assert future.cancel() is None
			assert future.is_done()
			assert cleaned.wait(5)
			assert future.status == a.Future.CANCELLED
		finally:
			thread.stop()

	# Do not interrupt an already running cancellation cleanup during shutdown.
	# ----------------------------------------------------------------------
	@classmethod
	def test_stop_during_cleanup(cls):
		thread   = a.Thread()
		entered  = Event()
		cleaning = Event()
		cleaned  = Event()
		thread.start()

		try:
			future = thread.run(cls._wait, entered, cleaned, cleaning)
			assert entered.wait(5)
			canceller = NativeThread(target=future.cancel)
			canceller.start()
			assert cleaning.wait(5)
		finally:
			thread.stop()
			canceller.join(timeout=5)

		assert cleaned.is_set()
		assert future.status == a.Future.CANCELLED

	# Preserve accepted work and cancellation before the worker starts.
	# ----------------------------------------------------------------------
	@classmethod
	def test_before_start(cls):
		thread     = a.Thread()
		called     = Event()
		future     = thread.run(pow, 2, 3)
		cancelled  = thread.run(called.set)
		cancellers = [NativeThread(target=cancelled.cancel) for _ in range(4)]
		for caller in cancellers:
			caller.start()
		for caller in cancellers:
			caller.join()

		assert cancelled.is_done()
		thread.start()

		try:
			assert future.get_result(timeout=5) == 8
			assert cancelled.status == a.Future.CANCELLED
			assert not called.is_set()
		finally:
			thread.stop()

	# Preserve cancellation when an executing synchronous operation returns.
	# ----------------------------------------------------------------------
	@classmethod
	def test_cancel_during_execution(cls):
		thread   = a.Thread()
		entered  = Event()
		released = Event()
		errors   = []
		thread.start()

		try:
			thread.run(cls._capture_errors, errors).get_result(timeout=5)
			future = thread.run(cls._block, entered, released)
			assert entered.wait(5)
			canceller = NativeThread(target=future.cancel)
			canceller.start()
			released.set()
			canceller.join(timeout=5)
			assert not canceller.is_alive()
			assert thread.run(pow, 2, 3).get_result(timeout=5) == 8
			assert future.status == a.Future.SUCCEEDED
			assert future.get_result() == 42
			assert not errors
		finally:
			released.set()
			thread.stop()

	# Cancel a returned native Future without assuming every awaitable is a Task.
	# ----------------------------------------------------------------------
	@classmethod
	def test_native_future(cls):
		thread = a.Thread()
		thread.start()

		try:
			pending = thread.run(asyncio.Future)
			assert thread.run(pow, 2, 3).get_result(timeout=5) == 8
		finally:
			thread.stop()

		assert pending.status == a.Future.CANCELLED

	# Execute on the real main OS thread and preserve its identity.
	# ----------------------------------------------------------------------
	@classmethod
	def test_main(cls):
		thread  = a.Thread.get_main()
		stopper = NativeThread(target=thread.stop)
		assert thread is a.Thread.get_main()

		try:
			a.Thread(main_thread())
		except TypeError:
			assert True
		else:
			assert False, 'A second main Thread was created'

		thread.run(stopper.start)
		thread.start()
		stopper.join(timeout=5)
		assert not stopper.is_alive()

	# Return a native task from two separate submitted invocations.
	# ----------------------------------------------------------------------
	@staticmethod
	def _get_native_task(shared, release):
		if not shared:
			shared.append(asyncio.create_task(release.aget_result()))

		return shared[0]

	# Reject a second ownership claim without cancelling the first operation.
	# ----------------------------------------------------------------------
	@classmethod
	def test_native_ownership(cls):
		thread  = a.Thread()
		release = a.Future()
		shared  = []
		thread.start()

		try:
			first  = thread.run(cls._get_native_task, shared, release)
			second = thread.run(cls._get_native_task, shared, release)

			try:
				second.get_result(timeout=5)
			except RuntimeError as error:
				assert str(error) == 'Native execution already has an owner'
			else:
				assert False, 'Two operations own the same Task'

			assert second.status == a.Future.FAILED
			assert first.status == a.Future.ENGAGED
			assert second.cancel() is None
			release.set_result(19)
			assert first.get_result(timeout=5) == 19
		finally:
			if not release.is_done():
				release.set_result(None)

			thread.stop()

	# Exercise current-loop work without starting or stopping its external owner.
	# ----------------------------------------------------------------------
	@classmethod
	async def _borrowed_loop(cls):
		thread = a.Thread.get_current()

		try:
			thread.start()
		except RuntimeError:
			assert a.Thread.get_current() is thread
		else:
			assert False, 'Nested start replaced the running loop'

		assert await thread.run(get_ident).aget_result(timeout=5) == get_ident()
		assert await thread.run(cls._identify).aget_result(timeout=5) == get_ident()

		called = Event()
		future = thread.run(called.set, delay=60)
		await future.acancel()
		assert future.status == a.Future.CANCELLED
		assert not called.is_set()

		started = monotonic()
		assert await thread.run(monotonic, delay=0.01).aget_result(timeout=5) >= started + 0.01
		assert await thread.run(pow, 2, 3).aget_result(timeout=5) == 8

	# Verify that local submissions respect the foreign event loop's identity.
	# ----------------------------------------------------------------------
	@classmethod
	def test_borrowed_loop(cls):
		with ThreadPoolExecutor(max_workers=1) as executor:
			executor.submit(asyncio.run, cls._borrowed_loop()).result(timeout=15)

	# The returned lifetime owns shutdown and retains identity until cleanup.
	# ----------------------------------------------------------------------
	@classmethod
	def test_lifetime(cls):
		for cancel in (False, True):
			thread          = a.Thread()
			lifetime_future = thread.start()
			entered  = Event()
			cleaned  = Event()

			try:
				assert lifetime_future is thread.start()
				assert lifetime_future.status == a.Future.ENGAGED
				operation = thread.run(cls._wait, entered, cleaned)
				assert entered.wait(5)

				if cancel:
					lifetime_future.cancel()
				else:
					thread.stop()

				assert cleaned.is_set()
				assert operation.is_done()
				assert lifetime_future.get_result(timeout=5) is None
			finally:
				thread.stop()

	# Confirm that the root operation and destination expose one canonical Future.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _identify_lifetime():
		return a.Future.get_current()

	# Propagate a root outcome only after the destination has retired its work.
	# ----------------------------------------------------------------------
	@classmethod
	def test_root_lifetime(cls):
		thread          = a.Thread()
		lifetime_future = thread.start(cls._identify_lifetime)
		assert lifetime_future.get_result(timeout=5) is lifetime_future
		thread.stop()

		thread   = a.Thread()
		lifetime_future = thread.start(partial(int, 'invalid'))

		try:
			lifetime_future.get_result(timeout=5)
		except ValueError:
			assert lifetime_future.status == a.Future.FAILED
		else:
			assert False, 'Root failure was not propagated'

	# Keep the worker alive while root cleanup awaits dependent operations.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _retire_root(entered, cleaning, released, cleaned):
		thread = a.Thread.get_current()
		child  = thread.run(released.aget_result)

		try:
			entered.set_result((a.Future.get_current(), asyncio.get_running_loop()))
			await a.Future()
		finally:
			cleaning.set_result(None)
			await child
			assert await thread.run(pow, 2, 3) == 8
			cleaned.set_result(None)

	# A cancellation request must drain the root before cancelling other work.
	# ----------------------------------------------------------------------
	@classmethod
	def test_root_cancellation(cls):
		entered  = a.Future()
		cleaning = a.Future()
		released = a.Future()
		cleaned  = a.Future()
		thread   = a.Thread()
		lifetime_future = thread.start(partial(cls._retire_root, entered, cleaning, released, cleaned))

		try:
			assert entered.get_result(timeout=5)[0] is lifetime_future
			canceller = NativeThread(target=lifetime_future.cancel)
			canceller.start()
			cleaning.get_result(timeout=5)
			assert not lifetime_future.is_done()
		finally:
			released.set_result(None)

		canceller.join(timeout=5)
		assert not canceller.is_alive()
		assert lifetime_future.status == a.Future.CANCELLED
		assert cleaned.is_done()
		thread.stop()

	# Interrupt native loop execution rather than request normal Thread shutdown.
	# ----------------------------------------------------------------------
	@staticmethod
	def _interrupt_loop():
		raise KeyboardInterrupt('Interrupted native loop')

	# Serve an adopted destination so an expected native interruption is observed.
	# ----------------------------------------------------------------------
	@classmethod
	def _serve_interrupted_root(cls, entered, cleaning, released, cleaned, interrupted):
		try:
			a.Thread.get_current().start(partial(cls._retire_root, entered, cleaning, released, cleaned))
		except KeyboardInterrupt as error:
			interrupted.set_result(error)

	# Preserve dependent cleanup across native loop exits, including during release.
	# ----------------------------------------------------------------------
	@classmethod
	def test_interrupted_root_lifetime(cls):
		for interrupt in (False, True):
			entered     = a.Future()
			cleaning    = a.Future()
			released    = a.Future()
			cleaned     = a.Future()
			interrupted = a.Future()

			native_thread = NativeThread(target=partial(
				cls._serve_interrupted_root, entered, cleaning, released, cleaned, interrupted
			), daemon=True)
			native_thread.start()

			try:
				lifetime_future, loop = entered.get_result(timeout=5)
				operation = cls._interrupt_loop if interrupt else loop.stop
				loop.call_soon_threadsafe(operation)
				cleaning.get_result(timeout=5)
				assert not lifetime_future.is_done()

				loop.call_soon_threadsafe(operation)
			finally:
				released.set_result(None)
				native_thread.join(timeout=5)

			assert not native_thread.is_alive()
			assert cleaned.is_done()
			if interrupt:
				assert lifetime_future.status == a.Future.FAILED
				try:
					lifetime_future.get_result(timeout=5)
				except KeyboardInterrupt as error:
					assert error is interrupted.get_result(timeout=5)
				else:
					assert False, 'Native loop failure was not propagated'
			else:
				assert lifetime_future.status == a.Future.CANCELLED
				assert not interrupted.is_done()
