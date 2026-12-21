# ==============================================================================
# TEST FUTURE
# ==============================================================================
# PURPOSE:
# Verify independent observation and terminal execution outcomes.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Cross-thread execution and completion assertions.
# Delegates: Scheduling and result publication to Core.
# ==============================================================================

import asyncio

from threading import Barrier, Event, Thread as NativeThread
from types     import coroutine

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
			await release.aget_result()
			cleaned.set()

	# Exercise normal and cancelled result handles alongside native tasks.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _partition():
		ready   = a.Future()
		pending = a.Future()
		native  = asyncio.get_running_loop().create_future()

		ready.set_result(7)
		done, remaining = await a.await_first(ready, ready, pending, native)
		assert done == {ready}
		assert remaining == {pending, native}
		assert not pending.is_done() and not native.done()

		await a.cancel_all(pending, pending, ready)
		assert await a.cancel_all() is None
		assert pending.status == a.Future.CANCELLED
		assert ready.get_result() == 7
		native.cancel()
		done, remaining = await a.await_all(ready, pending, native)
		assert done == {ready, pending, native}
		assert not remaining
		assert ready.get_result() == 7
		assert pending.status == a.Future.CANCELLED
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
		assert not future.is_done()

		future.set_result(9)
		assert await future.aget_result() == 9
		assert await a.await_all(future) == ({future}, set())

	# Verify opt-in group cancellation, terminal partitions and independent outcomes.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _group_cancellation():
		for wait in (a.await_all, a.await_first):
			future = a.Future()
			native = asyncio.get_running_loop().create_future()
			waiter = asyncio.create_task(wait(future, native, cancel_on_error=True))
			await asyncio.sleep(0)
			waiter.cancel('original')
			try:
				await waiter
			except asyncio.CancelledError as error:
				assert error.args == ('original',)
			else:
				assert False, 'Cancellation was lost'
			assert future.status == a.Future.CANCELLED and native.cancelled()

		ready   = a.Future()
		pending = a.Future()
		ready.set_result(7)
		assert await a.await_first(ready, pending, cancel_others=True) == ({ready, pending}, set())
		assert ready.get_result() == 7 and pending.status == a.Future.CANCELLED
		assert await a.await_first(cancel_others=True) == (set(), set())

	# Expire observation without cancelling or replacing any operation.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _group_timeout():
		for wait in (a.await_all, a.await_first):
			pending = a.Future()
			native  = asyncio.get_running_loop().create_future()
			assert await wait(timeout=0) == (set(), set())
			assert await wait(pending, native, timeout=0.01, cancel_on_error=True) == (set(), {pending, native})
			assert not pending.is_done() and not native.done()
			pending.set_result(7)
			native.set_result(8)
			assert await wait(pending, native, timeout=0) == ({pending, native}, set())

		ready = a.Future()
		gate  = a.Future()
		ready.set_result(9)
		assert await a.await_all(ready, gate, timeout=0) == ({ready}, {gate})
		assert await a.await_first(gate, timeout=0.01, cancel_others=True) == (set(), {gate})
		assert not gate.is_done()

		done, pending = await a.await_all(gate.aget_result(), timeout=0)
		assert not done and len(pending) == 1
		future = next(iter(pending))
		assert isinstance(future, a.Future) and not future.is_done()
		gate.set_result(42)
		assert await a.await_all(future, timeout=5) == ({future}, set())
		assert future.get_result() == 42

		other = a.Future()
		assert await a.await_first(ready, other, timeout=0, cancel_others=True) == ({ready, other}, set())
		assert other.status == a.Future.CANCELLED

		ready = a.Future()
		other = a.Future()
		asyncio.get_running_loop().call_soon(ready.set_result, 7)
		assert await a.await_first(ready, other, timeout=5, cancel_others=True) == ({ready, other}, set())
		assert ready.get_result() == 7 and other.status == a.Future.CANCELLED

	# Drain actual execution cleanup despite repeated observer cancellation.
	# ----------------------------------------------------------------------
	@classmethod
	async def _group_cleanup(cls, thread):
		for wait, options in ((a.await_all, {}), (a.await_first, {}),
			(a.await_first, {'cancel_others': True})):
			entered  = Event()
			cleaning = Event()
			cleaned  = Event()
			release  = a.Future()
			ready    = a.Future()
			future   = thread.run(cls._hold, entered, cleaning, release, cleaned)

			try:
				assert await asyncio.to_thread(entered.wait, 5)
				waiter = asyncio.create_task(wait(future, ready, cancel_on_error=True, **options))
				await asyncio.sleep(0)
				if options:
					ready.set_result(7)
				else:
					waiter.cancel('original')

				assert await asyncio.to_thread(cleaning.wait, 5)
				assert not waiter.done() and future.status == a.Future.CANCELLING
				waiter.cancel('drain')
				await asyncio.sleep(0)
				waiter.cancel('again')
				await asyncio.sleep(0)
				assert not waiter.done() and not cleaned.is_set()
				release.set_result(None)
				try:
					await asyncio.wait_for(waiter, 5)
				except asyncio.CancelledError as error:
					assert error.args == (('drain' if options else 'original'),)
				else:
					assert False, 'Observer cancellation was lost'
				assert cleaned.is_set() and future.status == a.Future.CANCELLED
			finally:
				release.set_result(None)

	# Verify direct cancellation retains ownership of the drain when its caller is cancelled.
	# ----------------------------------------------------------------------
	@classmethod
	async def _cancel_drain(cls, thread):
		entered  = Event()
		cleaning = Event()
		cleaned  = Event()
		release  = a.Future()
		future   = thread.run(cls._hold, entered, cleaning, release, cleaned)

		try:
			assert await asyncio.to_thread(entered.wait, 5)
			waiter = asyncio.create_task(future.acancel())
			assert await asyncio.to_thread(cleaning.wait, 5)
			waiter.cancel('drain')
			await asyncio.sleep(0)
			waiter.cancel('again')
			await asyncio.sleep(0)
			assert not waiter.done() and not cleaned.is_set()
			release.set_result(None)

			try:
				await asyncio.wait_for(waiter, 5)
			except asyncio.CancelledError as error:
				assert error.args == ('drain',)
			else:
				assert False, 'Cancellation of the caller was lost'

			assert cleaned.is_set() and future.status == a.Future.CANCELLED
		finally:
			release.set_result(None)

	# Preserve native handles and operation outcomes when racing with cancellation.
	# ----------------------------------------------------------------------
	@classmethod
	async def _group_native(cls):
		for error in (None, ValueError('cleanup failed')):
			entered = a.Future()
			ready   = a.Future()
			native  = asyncio.create_task(cls._cancel_outcome(entered, error))
			await entered.aget_result(timeout=5)
			ready.set_result(7)
			done, pending = await a.await_first(ready, native, cancel_others=True)
			assert done == {ready, native} and not pending
			assert ready.get_result() == 7
			if error is None:
				assert native.result() == 42
			else:
				assert native.exception() is error

		entered = a.Future()
		ready   = a.Future()
		native  = asyncio.create_task(cls._cancel_outcome(entered, None))
		await entered.aget_result(timeout=5)
		ready.set_result(7)
		assert await a.await_first(ready, native, cancel_on_error=True) == ({ready}, {native})
		assert not native.done()
		native.cancel()
		assert await native == 42

	# Hold synchronous work after cancellation until its owner releases it.
	# ----------------------------------------------------------------------
	@staticmethod
	def _block(entered, release):
		entered.set()
		assert release.wait(5)
		return 42

	# Compete for an independent result without coordinating producers.
	# ----------------------------------------------------------------------
	@staticmethod
	def _publish_race(future, barrier, value, errors):
		try:
			barrier.wait(timeout=5)
			if isinstance(value, BaseException):
				assert future.cancel(value) is None
			else:
				assert future.set_result(value) is None
		except BaseException as error:
			errors.append(error)

	# Observe the winning publication while competing native threads finish.
	# ----------------------------------------------------------------------
	@classmethod
	async def _check_publication_race(cls, values):
		future  = a.Future()
		barrier = Barrier(len(values) + 1)
		errors  = []
		workers = [NativeThread(target=cls._publish_race, args=(future, barrier, value, errors)) for value in values]
		waiter  = asyncio.create_task(future.aget_result(timeout=5))

		await asyncio.sleep(0)
		for worker in workers:
			worker.start()

		try:
			barrier.wait(timeout=5)
			try:
				result = await waiter
				assert future.status == a.Future.SUCCEEDED
				assert any(result is value for value in values if not isinstance(value, BaseException))
				assert future.get_result() is result
			except ValueError as error:
				assert future.status == a.Future.CANCELLED
				assert any(error is value for value in values)
		finally:
			for worker in workers:
				worker.join(timeout=5)
				assert not worker.is_alive()

		assert not errors
		assert future.is_done()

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
			cancellation = asyncio.create_task(future.acancel())
			assert await asyncio.to_thread(cleaning.wait, 5)
			assert future.status == a.Future.CANCELLING
			try:
				future.set_result(None)
			except RuntimeError:
				assert future.status == a.Future.CANCELLING
			else:
				assert False, 'External publication replaced cancelling execution'

			assert not cancellation.done()

			waiter = asyncio.create_task(a.await_all(future))
			await asyncio.sleep(0)
			assert not waiter.done()
			assert not cleaned.is_set()

			release.set_result(None)
			assert await asyncio.wait_for(waiter, 5) == ({future}, set())
			assert cleaned.is_set()
			await cancellation
			assert future.status == a.Future.CANCELLED
		finally:
			if not release.is_done():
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
			cancellation = asyncio.create_task(future.acancel())
			await asyncio.sleep(0)
			assert future.status == a.Future.CANCELLING

			waiter = asyncio.create_task(a.await_all(future))
			await asyncio.sleep(0)
			assert not waiter.done()

			release.set()
			assert await asyncio.wait_for(waiter, 5) == ({future}, set())
			await cancellation
			assert future.status == a.Future.SUCCEEDED
			assert future.get_result() == 42
		finally:
			release.set()

	# Observe cancellation before the destination starts without executing it.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _queued():
		thread = a.Thread()
		called = Event()
		future = thread.run(called.set)
		await future.acancel()
		assert future.status == a.Future.CANCELLED
		assert await a.await_all(future) == ({future}, set())
		waiter = asyncio.create_task(a.await_all(future))

		thread.start()
		try:
			assert await asyncio.wait_for(waiter, 5) == ({future}, set())
			assert not called.is_set()
		finally:
			await thread.astop()

	# Observe completion of delayed work after Thread shutdown.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _shutdown(thread):
		future = thread.run(pow, 2, 3, delay=60)
		await thread.astop()
		assert future.status == a.Future.CANCELLED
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
	def test_partition(cls):
		asyncio.run(cls._partition())
		asyncio.run(cls._cancel_waiter())
		asyncio.run(cls._group_cancellation())
		asyncio.run(cls._group_native())
		asyncio.run(cls._group_timeout())

	# Preserve the lifetime of cancelled async and synchronous executions.
	# ----------------------------------------------------------------------
	@classmethod
	def test_execution(cls):
		thread = a.Thread()
		thread.start()

		try:
			asyncio.run(cls._cleanup(thread))
			asyncio.run(cls._group_cleanup(thread))
			asyncio.run(cls._cancel_drain(thread))
			asyncio.run(cls._sync(thread))
		finally:
			thread.stop()

	# Preserve completion of pre-start and delayed cancelled operations.
	# ----------------------------------------------------------------------
	@classmethod
	def test_shutdown(cls):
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
	def test_observer_race(cls):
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

	# Preserve exception objects as successful values and isolate wait timeouts.
	# ----------------------------------------------------------------------
	@classmethod
	def test_values(cls):
		future = a.Future()
		error  = ValueError('ordinary value')

		try:
			future.get_result(timeout=0)
		except TimeoutError:
			assert future.status == a.Future.FREE
		else:
			assert False, 'Unresolved Future returned a result'

		future.set_result(error)
		assert future.status == a.Future.SUCCEEDED
		assert future.get_result() is error
		assert not hasattr(future, 'set_exception')
		assert not hasattr(future, 'add_done_callback')

	# Compose an existing Future with fresh coroutine operations.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _mixed():
		value = a.Future()
		value.set_result(7)
		pending = a.Future()
		coroutine = pending.acancel()

		done, remaining = await a.await_all(value, coroutine, coroutine)
		assert len(done) == 2
		assert not remaining
		assert value in done
		assert all(item.is_done() for item in done)
		assert pending.status == a.Future.CANCELLED

	# Check coroutine admission and identity preservation.
	# ----------------------------------------------------------------------
	@classmethod
	def test_mixed(cls):
		asyncio.run(cls._mixed())

	# Keep synchronous waiters and independent asynchronous timeouts on one outcome.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _independent_timeout():
		future = a.Future()

		try:
			await future.aget_result(timeout=0)
		except TimeoutError:
			assert future.status == a.Future.FREE
		else:
			assert False, 'Unresolved Future returned an asynchronous result'

		value = a.Future()
		value.set_result(None)
		assert await a.await_first(value, future) == ({value}, {future})
		assert not future.is_done()
		future.set_result(17)
		assert await future.aget_result(timeout=0) == 17
		assert await a.await_all(value, future) == ({value, future}, set())

	# Exercise ready groups and abandoned bounded observations.
	# ----------------------------------------------------------------------
	@classmethod
	def test_independent_timeout(cls):
		asyncio.run(cls._independent_timeout())

	# Preserve the actual outcome when a coroutine suppresses cancellation or cleanup fails.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _cancel_outcome(entered, error):
		try:
			entered.set_result(None)
			await a.Future().aget_result()
		except asyncio.CancelledError:
			if error is not None:
				raise error

		return 42

	# Exercise cancellation races through the actual execution owner.
	# ----------------------------------------------------------------------
	@classmethod
	async def _check_cancel_outcomes(cls, thread):
		for error in (None, ValueError('cleanup failed')):
			entered = a.Future()
			future  = thread.run(cls._cancel_outcome, entered, error)
			await entered.aget_result(timeout=5)
			try:
				future.set_result(None)
			except RuntimeError:
				assert future.status == a.Future.ENGAGED
			else:
				assert False, 'External publication replaced engaged execution'

			assert await future.acancel() is None
			assert future.set_result(None) is None

			if error is None:
				assert future.status == a.Future.SUCCEEDED
				assert future.get_result() == 42
			else:
				assert future.status == a.Future.FAILED
				try:
					future.get_result()
				except ValueError as failure:
					assert failure is error
				else:
					assert False, 'Cleanup failure was lost'

	# Preserve success and failure as distinct outcomes of cancellation.
	# ----------------------------------------------------------------------
	@classmethod
	def test_cancel_outcomes(cls):
		thread = a.Thread()
		thread.start()

		try:
			asyncio.run(cls._check_cancel_outcomes(thread))
		finally:
			thread.stop()

	# Verify independent synchronous observers on the same execution destination.
	# ----------------------------------------------------------------------
	@classmethod
	def test_shared_admission_lock(cls):
		thread  = a.Thread()
		release = Event()
		entered = Event()
		thread.start()

		try:
			future = thread.run(cls._block, entered, release)
			assert entered.wait(5)
			barrier = Barrier(3)
			errors  = []
			observers = [NativeThread(target=cls._run_observer, args=(future, barrier, errors)) for _ in range(2)]

			for observer in observers:
				observer.start()

			barrier.wait(timeout=5)
			try:
				future.get_result(timeout=0.001)
			except TimeoutError:
				assert future.status == a.Future.ENGAGED
			else:
				assert False, 'Unfinished execution returned early'
			finally:
				release.set()

			for observer in observers:
				observer.join(timeout=5)
				assert not observer.is_alive()

			assert not errors
			assert future.get_result(timeout=5) == 42
		finally:
			release.set()
			thread.stop()

	# Keep ownership of a coroutine even before its first scheduled step.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _group_ownership():
		ready   = a.Future()
		release = a.Future()
		ready.set_result(None)
		coroutine = release.aget_result()

		done, pending = await a.await_first(ready, coroutine)
		assert done == {ready}
		assert len(pending) == 1
		future = next(iter(pending))

		try:
			await a.await_all(coroutine)
		except TypeError:
			assert not future.is_done()
		else:
			assert False, 'An already admitted coroutine was submitted again'
		finally:
			release.set_result(17)

		assert await future.aget_result(timeout=5) == 17

	# Verify a borrowed loop retains the coroutine after its group observer returns.
	# ----------------------------------------------------------------------
	@classmethod
	def test_group_ownership(cls):
		asyncio.run(cls._group_ownership())

	# Preserve one outcome across competing publishers and cancellation.
	# ----------------------------------------------------------------------
	@classmethod
	def test_publication_race(cls):
		for _ in range(30):
			asyncio.run(cls._check_publication_race((object(), object(), object())))
			asyncio.run(cls._check_publication_race((object(), object(), ValueError('cancel reason'))))

	# Check the cancellation reason and immutable independent outcomes.
	# ----------------------------------------------------------------------
	@classmethod
	def test_terminal_contract(cls):
		future = a.Future()
		reason = ValueError('cancel reason')
		assert future.status == a.Future.FREE
		assert future.cancel(reason) is None
		assert future.status == a.Future.CANCELLED
		assert future.cancel(RuntimeError('later reason')) is None

		try:
			future.get_result()
		except ValueError as error:
			assert error is reason
		else:
			assert False, 'Cancellation reason was lost'

		assert future.set_result(1) is None
		assert future.status == a.Future.CANCELLED

		try:
			future.get_result()
		except ValueError as error:
			assert error is reason
		else:
			assert False, 'Late publication changed the cancellation reason'

		succeeded = a.Future()
		assert succeeded.set_result(1) is None
		assert succeeded.set_result(2) is None
		assert succeeded.cancel() is None
		assert succeeded.status == a.Future.SUCCEEDED
		assert succeeded.get_result() == 1

		try:
			future.status = a.Future.FREE
		except AttributeError:
			assert future.is_done()
		else:
			assert False, 'Status is writable'

	# Verify cancellation of individual waiting leaves the producer alive.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _individual_observer():
		future = a.Future()
		first  = asyncio.ensure_future(future)
		second = asyncio.ensure_future(future)
		await asyncio.sleep(0)
		first.cancel()
		await asyncio.gather(first, return_exceptions=True)
		assert future.status == a.Future.FREE
		future.set_result(25)
		assert await second == 25
		assert await future == 25

	# Preserve independent result observation on the same event loop.
	# ----------------------------------------------------------------------
	@classmethod
	def test_individual_observer(cls):
		asyncio.run(cls._individual_observer())

	# Reject direct waiting on or cancelling one's own execution.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _self_wait(holder):
		future = await holder.aget_result()
		for operation in (future, future.aget_result(), future.acancel()):
			try:
				await operation
			except RuntimeError:
				assert future.status == a.Future.ENGAGED
			else:
				assert False, 'Operation waited on its own completion'

		return 33

	# Preserve execution after a direct self-wait is rejected.
	# ----------------------------------------------------------------------
	@classmethod
	def test_self_wait(cls):
		thread = a.Thread()
		holder = a.Future()
		thread.start()

		try:
			future = thread.run(cls._self_wait, holder)
			holder.set_result(future)
			assert future.get_result(timeout=5) == 33
		finally:
			thread.stop()

	# Obtain the same handle from within an asynchronous operation and its caller.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _current():
		future = a.Future.get_current()
		assert future is not None
		assert future is a.Future.get_current()
		assert future.status == a.Future.ENGAGED

		for operation in (future, future.aget_result(), future.acancel()):
			try:
				await operation
			except RuntimeError:
				assert future.status == a.Future.ENGAGED
			else:
				assert False, 'The current Future accepted a self-wait'

		await asyncio.sleep(0)
		assert future is a.Future.get_current()
		return future

	# Preserve native Task identity, group admission and synchronous execution.
	# ----------------------------------------------------------------------
	@classmethod
	async def _current_handles(cls):
		thread = a.Thread.get_current()
		parent = a.Future.get_current()
		assert parent is not None

		native = asyncio.create_task(cls._current())
		future = await native
		assert future is not parent
		assert await future.aget_result(timeout=5) is future
		assert a.Future.get_current() is parent

		future = thread.run(cls._current)
		assert await future.aget_result(timeout=5) is future

		future = thread.run(a.Future.get_current)
		assert await future is future

		value = a.Future()
		outer = thread.run(lambda: value)
		assert await outer.aget_result(timeout=5) is value
		assert value.status == a.Future.FREE
		value.set_result(42)
		assert await value == 42

		done, pending = await a.await_all(cls._current())
		assert not pending and len(done) == 1
		future = next(iter(done))
		assert future.get_result() is future

		assert a.Future.get_current() is parent

	# Verify that an unmanaged synchronous callback does not adopt queued work.
	# ----------------------------------------------------------------------
	@classmethod
	async def _current_callback(cls):
		loop = asyncio.get_running_loop()
		seen = loop.create_future()
		loop.call_soon(cls._record_current, seen)
		assert await seen is None

	# Publish the callback's current execution, if any.
	# ----------------------------------------------------------------------
	@staticmethod
	def _record_current(seen):
		seen.set_result(a.Future.get_current())

	# Publish the adopted handle before blocking and preserve cleanup.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _current_cleanup(entered, cleaning, release):
		entered.set_result(a.Future.get_current())
		try:
			await asyncio.Future()
		finally:
			cleaning.set_result(None)
			await release.aget_result()

	# Cancel an adopted native Task and wait for its actual cleanup.
	# ----------------------------------------------------------------------
	@classmethod
	async def _cancel_current(cls):
		entered  = a.Future()
		cleaning = a.Future()
		release  = a.Future()
		native   = asyncio.create_task(cls._current_cleanup(entered, cleaning, release))
		future   = await entered.aget_result(timeout=5)

		try:
			cancel = asyncio.create_task(future.acancel())
			await cleaning.aget_result(timeout=5)
			assert future.status == a.Future.CANCELLING
			assert not native.done() and not cancel.done()
		finally:
			release.set_result(None)

		await asyncio.wait_for(cancel, 5)
		assert native.cancelled()
		assert future.status == a.Future.CANCELLED

	# Return an immediate result from a Task that may finish during creation.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _current_immediate():
		return a.Future.get_current()

	# Preserve the handle through the native generic awaitable protocol.
	# ----------------------------------------------------------------------
	@staticmethod
	@coroutine
	def _current_generic():
		return (yield from TestFuture._current().__await__())

	# Report an adopted Task's failure through both native and Core handles.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _current_failure(entered, error):
		entered.set_result(a.Future.get_current())
		raise error

	# Verify outcomes for immediate, generic and failing native executions.
	# ----------------------------------------------------------------------
	@classmethod
	async def _current_outcomes(cls):
		thread = a.Thread.get_current()
		future = thread.run(cls._current_immediate)
		assert await future.aget_result(timeout=5) is future

		future = thread.run(cls._current_generic)
		assert await future.aget_result(timeout=5) is future

		entered = a.Future()
		error   = ValueError('native failure')
		native  = asyncio.create_task(cls._current_failure(entered, error))
		future  = await entered.aget_result(timeout=5)
		assert await a.await_all(native, future) == ({native, future}, set())
		assert future.status == a.Future.FAILED
		assert native.exception() is error

		try:
			await future
		except ValueError as failure:
			assert failure is error
		else:
			assert False, 'Direct await lost the failure'

		try:
			future.get_result()
		except ValueError as failure:
			assert failure is error
		else:
			assert False, 'Native failure was lost'

	# Preserve the original coroutine identity with a deferred custom factory.
	# ----------------------------------------------------------------------
	@staticmethod
	def _deferred_factory(loop, coroutine, **kwargs):
		return asyncio.Task(coroutine, loop=loop, **kwargs)

	# Exercise canonical identity with default and custom Task creation.
	# ----------------------------------------------------------------------
	@classmethod
	async def _current_factory(cls):
		loop = asyncio.get_running_loop()
		await cls._current_handles()
		await cls._current_callback()
		await cls._cancel_current()
		await cls._current_outcomes()

		factory   = loop.get_task_factory()
		factories = [cls._deferred_factory]
		if hasattr(asyncio, 'eager_task_factory'):
			factories.append(asyncio.eager_task_factory)

		try:
			for selected in factories:
				loop.set_task_factory(selected)
				if selected is cls._deferred_factory:
					await cls._group_ownership()

				await cls._current_handles()
				await cls._cancel_current()
				await cls._current_outcomes()
		finally:
			loop.set_task_factory(factory)

	# Verify the same handle for managed and lazily adopted native executions.
	# ----------------------------------------------------------------------
	@classmethod
	def test_current_execution(cls):
		assert a.Future.get_current() is None
		asyncio.run(cls._current_factory())
		assert a.Future.get_current() is None

		thread = a.Thread()
		thread.start()
		try:
			future = thread.run(cls._current)
			assert future.get_result(timeout=5) is future
			future = thread.run(a.Future.get_current)
			assert future.get_result(timeout=5) is future
		finally:
			thread.stop()
