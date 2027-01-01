# ==============================================================================
# TEST LIFECYCLE
# ==============================================================================
# PURPOSE:
# Verify canonical readiness, actual retirement and cancellation.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Native acceptance of lifecycle and composition behavior.
# Delegates: Execution and resource ownership to Core.
# ==============================================================================

from almasi import a


class TestLifecycle(a.Tester):

	@classmethod
	async def _exercise(cls):
		entered = a.Future()
		release = a.Future()
		closed  = a.Future()

		class Component(a.Lifecycle):

			async def __start__(self):
				entered.set_result(None)
				await release

			async def __stop__(self):
				closed.set_result(None)

		component = Component()
		assert await component.stop() is None
		thread    = a.Thread.get_current()
		starting  = thread.run(component.start)
		await entered
		assert not starting.is_done()
		second_future = thread.run(component.start, 'ignored')
		await a.sleep(0)
		assert not starting.is_done() and not second_future.is_done()
		await starting.acancel()
		assert starting.status == a.Future.CANCELLED
		assert not second_future.is_done()
		release.set_result(None)
		lifetime_future = await second_future
		assert not lifetime_future.is_done()

		assert await component.start('ignored') is lifetime_future
		assert not lifetime_future.is_done()

		await lifetime_future.acancel()
		assert closed.is_done()
		assert lifetime_future.status == a.Future.CANCELLED
		assert await component.stop() is lifetime_future

		lifetime_future = await component.start()
		assert await component.stop() is lifetime_future
		assert lifetime_future.is_done()

	# Verify cancellation during acquisition and ignored start during release.
	# ----------------------------------------------------------------------
	@classmethod
	async def _cancel_start(cls):
		entered_future = a.Future()
		closing_future = a.Future()
		release_future = a.Future()
		events         = []

		class Component(a.Lifecycle):

			async def __start__(self):
				events.append('start')
				entered_future.set_result(None)
				await a.Future()

			async def __stop__(self):
				events.append('stop')
				closing_future.set_result(None)
				await release_future

		component       = Component()
		worker_thread   = a.Thread.get_current()
		starting_future = worker_thread.run(component.start)
		await entered_future
		second_start_future = worker_thread.run(component.start)
		stopping_future = worker_thread.run(component.stop)
		await closing_future
		second_future = worker_thread.run(component.stop)
		third_start_future = worker_thread.run(component.start)
		await a.sleep(0)
		assert not stopping_future.is_done() and not third_start_future.is_done()
		release_future.set_result(None)
		lifetime_future = await stopping_future
		assert await second_future is lifetime_future
		assert await component.stop() is lifetime_future
		await a.await_all(starting_future, second_start_future, third_start_future)
		assert all(future.status == a.Future.CANCELLED for future in (
			starting_future, second_start_future, third_start_future))
		assert events == ['start', 'stop']

	# Withdraw an admitted lifetime before its startup hook can run.
	# ----------------------------------------------------------------------
	@classmethod
	async def _cancel_queued_start(cls):
		events = []

		class Component(a.Lifecycle):

			async def __start__(self):
				assert self._is_starting
				events.append('start')

		component       = Component()
		worker_thread   = a.Thread.get_current()
		starting_future = worker_thread.run(component.start)
		stopping_future = worker_thread.run(component.stop)

		lifetime_future = await stopping_future
		await a.await_all(starting_future)
		assert lifetime_future.status == a.Future.CANCELLED
		assert starting_future.status == a.Future.CANCELLED
		assert not component._is_starting and not events

		lifetime_future = await component.start()
		assert events == ['start']
		assert await component.stop() is lifetime_future

	@classmethod
	async def _failure(cls):
		closed = a.Future()

		class Component(a.Lifecycle):

			async def __start__(self):
				raise ValueError('startup')

			async def __stop__(self):
				closed.set_result(None)

		try:
			await Component().start()
		except ValueError as error:
			assert str(error) == 'startup'
			assert closed.is_done()
		else:
			assert False, 'Startup failure must propagate'

	@classmethod
	def test_lifecycle(cls):
		worker = a.Thread()
		worker.start()

		try:
			worker.run(cls._exercise).get_result(timeout=10)
			worker.run(cls._cancel_start).get_result(timeout=10)
			worker.run(cls._cancel_queued_start).get_result(timeout=10)
			worker.run(cls._failure).get_result(timeout=10)
		finally:
			worker.stop()

	# Verify live named ownership, replacement, empty composition and failure.
	# ----------------------------------------------------------------------
	@classmethod
	async def _composition(cls):
		class Component(a.Lifecycle):

			def __init__(self):
				self.finish = a.Future()
				self.closed = a.Future()

			async def __start__(self):
				assert self.__parent__ is owner

			async def __serve__(self):
				await self.finish

			async def __stop__(self):
				assert self.__parent__ is owner
				self.closed.set_result(None)

		class Owner(a.Lifecycle):

			__children__ = 'applications'

			def __init__(self):
				self.applications = {}

		owner = Owner()
		first = Component()
		assert owner.__parent__ is first.__parent__ is None
		await owner.register('first', first)
		assert first.__parent__ is owner
		await owner.register('first', first)

		for target in (owner, Owner()):
			try:
				await target.register('duplicate', first)
			except ValueError:
				assert 'duplicate' not in target.applications
			else:
				assert False, 'Duplicate ownership must be rejected'

		unused = Component()
		await owner.register('unused', unused)
		assert unused.__parent__ is owner
		await owner.unregister('unused')
		assert unused.__parent__ is None

		lifetime_future = await owner.start()

		try:
			second = Component()
			await owner.register('first', second)
			assert first.closed.is_done()
			assert first.__parent__ is None and second.__parent__ is owner
			assert not second.closed.is_done()
			assert owner.applications == {'first': second}

			await owner.unregister('first')
			assert second.closed.is_done()
			assert second.__parent__ is None
			assert not lifetime_future.is_done()

			third = Component()
			other = Component()
			await owner.register('third', third)
			await owner.register('other', other)
			third.finish.set_result(None)

			try:
				await lifetime_future.aget_result(timeout=5)
			except RuntimeError as error:
				assert str(error) == 'Owned child terminated: third'
			else:
				assert False, 'Unplanned completion must fail the owner'

			assert other.closed.is_done()
		finally:
			await owner.stop()

		assert third.__parent__ is other.__parent__ is owner

	@classmethod
	async def _rollback(cls):
		closed = a.Future()

		class Good(a.Lifecycle):

			async def __stop__(self):
				closed.set_result(None)

		class Bad(a.Lifecycle):

			async def __start__(self):
				raise ValueError('startup')

		class Owner(a.Lifecycle):

			__children__ = 'applications'

			def __init__(self):
				self.applications = {}

		owner = Owner()
		await owner.register('good', Good())
		await owner.register('bad', Bad())

		try:
			await owner.start()
		except ValueError as error:
			assert str(error) == 'startup'
			assert closed.is_done()
		else:
			assert False, 'Startup failure must roll back earlier children'

	# Release children acquired before the native composition is complete.
	# ----------------------------------------------------------------------
	@classmethod
	async def _rollback_partial(cls):
		events = []

		class Child(a.Lifecycle):

			async def __start__(self):
				events.append('start')

			async def __stop__(self):
				events.append('stop')

		class Owner(a.Lifecycle):

			__children__ = 'applications'

			def __init__(self):
				self.applications = {'early': Child(), 'later': Child()}

			async def __start__(self):
				await self.applications['early'].start()
				raise ValueError('composition failed')

		owner = Owner()

		try:
			await owner.start()
		except ValueError as error:
			assert str(error) == 'composition failed'
		else:
			assert False, 'Partial acquisition must fail startup'

		assert events == ['start', 'stop']
		await owner.stop()
		assert events == ['start', 'stop']

	# Preserve a failed child rollback as failed release of the owner.
	# ----------------------------------------------------------------------
	@classmethod
	async def _rollback_failure(cls):
		events = []

		class Good(a.Lifecycle):

			async def __stop__(self):
				events.append('release')
				raise RuntimeError('child release failed')

		class Bad(a.Lifecycle):

			async def __start__(self):
				raise ValueError('startup')

		class Owner(a.PersistentLifecycle):

			__children__ = 'applications'

			def __init__(self):
				self.applications = {'good': Good(), 'bad': Bad()}

			async def __destroy__(self):
				events.append('destroy')

		owner = Owner()

		try:
			await owner.start()
		except RuntimeError as error:
			assert str(error) == 'child release failed'
		else:
			assert False, 'Failed rollback must fail startup'

		assert not owner._is_starting and not owner._is_running

		try:
			await owner.destroy()
		except RuntimeError as error:
			assert str(error) == 'child release failed'
		else:
			assert False, 'Failed rollback must prevent destruction'

		assert events == ['release']

	@classmethod
	def test_composition(cls):
		worker = a.Thread()
		worker.start()

		try:
			worker.run(cls._composition).get_result(timeout=10)
			worker.run(cls._rollback).get_result(timeout=10)
			worker.run(cls._rollback_partial).get_result(timeout=10)
			worker.run(cls._rollback_failure).get_result(timeout=10)
		finally:
			worker.stop()

	# Verify dedicated execution, synchronous hooks and automatic child observation.
	# ----------------------------------------------------------------------
	@classmethod
	async def _dedicated(cls):
		events = []

		class Child(a.Lifecycle):

			finish = None  # Completion controlled by the acceptance scenario.

			def __init__(self):
				self.finish = a.Future()

			def __start__(self):
				events.append(('child start', a.Thread.get_current()))

			def __serve__(self):
				return self.finish

			def __stop__(self):
				events.append(('child stop', a.Thread.get_current()))

		class Owner(a.Lifecycle):

			__children__ = 'applications'  # Owned child mapping.
			__thread__   = 'thread'        # Independent execution destination.

			thread       = None  # Dedicated Thread during the lifetime.
			applications = None  # Declared owned composition.

			def __init__(self):
				self.applications = {}

			async def __start__(self):
				events.append(('owner acquire', a.Thread.get_current()))
				await self.__start_children__()
				events.append(('owner publish', a.Thread.get_current()))

			def __serve__(self):
				return a.Future()

			def __publish_child__(self, name, child):
				super().__publish_child__(name, child)

				if self.thread is not None:
					events.append(('child publication', a.Thread.get_current()))

			async def __stop__(self):
				events.append(('owner withdraw', a.Thread.get_current()))
				await self.__stop_children__()
				events.append(('owner release', a.Thread.get_current()))

		owner = Owner()
		child = Child()
		await owner.register('child', child)
		lifetime_future = await owner.start()
		worker          = owner.thread

		assert worker is not a.Thread.get_current()
		assert worker.start() is lifetime_future
		assert events == [(name, worker) for name in ('owner acquire', 'child start', 'owner publish')]
		child.finish.set_result(None)

		try:
			await lifetime_future.aget_result(timeout=5)
		except RuntimeError as error:
			assert str(error) == 'Owned child terminated: child'
		else:
			assert False, 'Custom serving must not hide child completion'

		assert owner.thread is None
		assert events == [(name, worker) for name in (
			'owner acquire', 'child start', 'owner publish', 'child stop', 'owner withdraw', 'owner release'
		)]
		assert await owner.stop() is lifetime_future

		events.clear()
		await owner.register('child', Child())
		lifetime_future = await owner.start()
		worker   = owner.thread

		assert await owner.stop() is lifetime_future
		assert lifetime_future.is_done()
		assert owner.thread is None
		assert events == [(name, worker) for name in (
			'owner acquire', 'child start', 'owner publish', 'owner withdraw', 'child stop', 'owner release'
		)]

		events.clear()
		await owner.register('child', Child())
		lifetime_future = await owner.start()
		owner_thread    = owner.thread

		try:
			events.clear()
			await owner.register('dynamic', Child())
			await owner.register('dynamic', Child())
			await owner.unregister('dynamic')
			await owner.unregister('absent')
			await owner_thread.run(owner.register, 'local', Child())
			await owner_thread.run(owner.unregister, 'local')

			assert events == [(name, owner_thread) for name in (
				'child start', 'child publication',
				'child start', 'child publication', 'child stop',
				'child publication', 'child stop',
				'child start', 'child publication', 'child publication', 'child stop'
			)]
			assert tuple(owner.applications) == ('child',)
			assert not lifetime_future.is_done()
		finally:
			await owner.stop()

	# Run acceptance on an actual dedicated worker and an independent caller.
	# ----------------------------------------------------------------------
	@classmethod
	def test_dedicated(cls):
		caller = a.Thread()
		caller.start()

		try:
			caller.run(cls._dedicated).get_result(timeout=10)
		finally:
			caller.stop()

	# Reject readiness when a child has retired during the remaining startup work.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_readiness(cls):
		class Owner(a.Lifecycle):

			__children__ = 'children'

			def __init__(self):
				self.children = {}

			async def __start__(self):
				await self.__start_children__()
				await self.children['child'].stop()

		owner = Owner()
		await owner.register('child', a.Lifecycle())

		try:
			await owner.start()
		except RuntimeError as error:
			assert str(error) == 'Owned child terminated: child'
		else:
			assert False, 'A retired child must prevent readiness'

	# Exercise the readiness boundary through the existing native runner.
	# ----------------------------------------------------------------------
	@classmethod
	def test_readiness(cls):
		worker_thread = a.Thread()
		worker_thread.start()

		try:
			worker_thread.run(cls._verify_readiness).get_result(timeout=10)
		finally:
			worker_thread.stop()

	# Verify results, forwarding and admission on inherited and dedicated destinations.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_update(cls):
		class Component(a.Lifecycle):

			def __update__(self, operation, *, delay):
				return operation, delay, a.Thread.get_current()

		class Dedicated(Component):

			__thread__ = 'thread'  # Independent execution destination.

			thread = None  # Destination while the component is active.

		for component in (Component(), Dedicated()):
			try:
				await component.update('value', delay=3)
			except RuntimeError:
				assert True
			else:
				assert False, 'An inactive component must reject updates'

			await component.start()

			try:
				owner_thread = component.thread if isinstance(component, Dedicated) else a.Thread.get_current()
				assert await component.update(operation='value', delay=3) == ('value', 3, owner_thread)
			finally:
				await component.stop()

			try:
				await component.update('value', delay=3)
			except RuntimeError:
				assert True
			else:
				assert False, 'A retired component must reject updates'

		component = a.Lifecycle()
		await component.start()

		try:
			try:
				await component.update()
			except NotImplementedError:
				assert True
			else:
				assert False, 'An absent update hook must be rejected'
		finally:
			await component.stop()

	# Exercise update serialization, immediate repeated start and retirement ordering.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_update_order(cls):
		entered_future = a.Future()
		release_future = a.Future()
		closed_future  = a.Future()
		events         = []

		class Component(a.Lifecycle):

			__thread__ = 'thread'  # Dedicated execution destination.

			thread = None  # Destination while active.

			async def __update__(self, value):
				assert a.Thread.get_current() is self.thread
				events.append(value)
				entered_future.set_result(None)
				await release_future
				return value

			def __stop__(self):
				events.append('stop')
				closed_future.set_result(None)

		component       = Component()
		caller_thread   = a.Thread.get_current()
		lifetime_future = await component.start()
		first_future    = caller_thread.run(component.update, 'first')

		try:
			await entered_future.aget_result(timeout=5)
			second_future = caller_thread.run(component.update, 'second')
			await caller_thread.run(lambda: None)

			assert events == ['first']
			assert not second_future.is_done()
			assert await caller_thread.run(component.start).aget_result(timeout=5) is lifetime_future

			release_future.set_result(None)
			assert await first_future.aget_result(timeout=5) == 'first'
			assert await second_future.aget_result(timeout=5) == 'second'
		finally:
			release_future.set_result(None)
			await component.stop()

		assert closed_future.is_done()
		assert events == ['first', 'second', 'stop']

	# Stop waits for the active update before the destination and its resources retire.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_update_stop(cls):
		entered_future = a.Future()
		release_future = a.Future()
		events         = []

		class Component(a.Lifecycle):

			async def __update__(self):
				entered_future.set_result(None)
				await release_future
				events.append('update')

			def __stop__(self):
				events.append('stop')

		class Dedicated(Component):

			__thread__ = 'thread'  # Independent execution destination.

			thread = None  # Destination while active.

		for component in (Component(), Dedicated()):
			entered_future = a.Future()
			release_future = a.Future()
			events.clear()

			caller_thread   = a.Thread.get_current()
			lifetime_future = await component.start()
			update_future   = caller_thread.run(component.update)

			try:
				await entered_future.aget_result(timeout=5)
				stopping_future = caller_thread.run(component.stop)
				await caller_thread.run(lambda: None)

				assert not stopping_future.is_done()
				assert not events
				assert await caller_thread.run(component.start).aget_result(timeout=5) is lifetime_future

				release_future.set_result(None)
				await update_future.aget_result(timeout=5)
				assert await stopping_future.aget_result(timeout=5) is lifetime_future
				assert events == ['update', 'stop']
			finally:
				release_future.set_result(None)
				await component.stop()

	# Verify explicit top-down updates and composition changes from an update hook.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_update_cascade(cls):
		events = []

		class Child(a.Lifecycle):

			async def __update__(self, value):
				events.append('child')
				if not isinstance(value, Exception):
					result = value
				else:
					raise value
				return result

		class Owner(a.Lifecycle):

			__children__ = 'children'  # Owned composition.

			children = None  # Named children.

			def __init__(self):
				self.children = {}

			async def __update__(self, value):
				await self.register('child', Child())
				result = await self.children['child'].update(value)
				await self.unregister('child')
				events.append('owner')
				return result

		owner = Owner()
		await owner.start()

		try:
			assert await owner.update('value') == 'value'
			assert events == ['child', 'owner'] and not owner.children

			try:
				await owner.update(ValueError('update failure'))
			except ValueError as error:
				assert str(error) == 'update failure'
			else:
				assert False, 'A descendant failure must propagate'

			assert events == ['child', 'owner', 'child']
			assert await owner.update('again') == 'again'
			assert not owner.children
		finally:
			await owner.stop()

	# Verify parent retirement after nested updates and restart of the same composition.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_update_restart(cls):
		events = []

		class Child(a.Lifecycle):

			async def __update__(self, entered_future, release_future):
				events.append('child update')
				entered_future.set_result(None)
				await release_future
				events.append('child updated')

			def __stop__(self):
				events.append('child stop')

		class Owner(a.Lifecycle):

			__children__ = 'children'  # Owned composition.

			children = None  # Named children.

			def __init__(self):
				self.children = {}

			async def __update__(self, entered_future, release_future):
				await self.children['child'].update(entered_future, release_future)
				events.append('owner updated')

			async def __stop__(self):
				await super().__stop__()
				events.append('owner stop')

		class Dedicated(Owner):

			__thread__ = 'thread'  # Independent execution destination.

			thread = None  # Destination while active.

		caller_thread = a.Thread.get_current()

		for owner in (Owner(), Dedicated()):
			previous_future = None
			child = Child()
			await owner.register('child', child)

			for _ in range(2):
				events.clear()
				entered_future = a.Future()
				release_future = a.Future()
				lifetime_future = await owner.start()

				try:
					assert lifetime_future is not previous_future
					update_future = caller_thread.run(owner.update, entered_future, release_future)
					await entered_future.aget_result(timeout=5)

					stopping_future = caller_thread.run(owner.stop)
					await caller_thread.run(lambda: None)
					assert not stopping_future.is_done()
					assert events == ['child update']

					release_future.set_result(None)
					await update_future.aget_result(timeout=5)
					assert await stopping_future.aget_result(timeout=5) is lifetime_future
					assert events == ['child update', 'child updated', 'owner updated', 'child stop', 'owner stop']
					assert owner.children['child'] is child
					previous_future = lifetime_future
				finally:
					release_future.set_result(None)
					await owner.stop()

	# Direct lifetime cancellation must also drain admitted updates before release.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_update_cancellation(cls):
		entered_future = a.Future()
		release_future = a.Future()
		closing_future = a.Future()
		closed_future  = a.Future()
		events         = []

		class Component(a.Lifecycle):

			__thread__ = 'thread'  # Independent execution destination.

			thread = None  # Destination while active.

			async def __update__(self):
				entered_future.set_result(None)
				try:
					await release_future
					events.append('update')
				finally:
					events.append('exit')

			async def __stop__(self):
				closing_future.set_result(None)
				await closed_future
				events.append('stop')

		component       = Component()
		caller_thread   = a.Thread.get_current()
		lifetime_future = await component.start()
		update_future   = caller_thread.run(component.update)

		try:
			await entered_future.aget_result(timeout=5)
			stopping_future = caller_thread.run(lifetime_future.acancel)
			await caller_thread.run(lambda: None)

			assert lifetime_future.status == a.Future.CANCELLING
			assert not closing_future.is_done()
			assert not stopping_future.is_done()

			release_future.set_result(None)
			await update_future.aget_result(timeout=5)
			await closing_future.aget_result(timeout=5)
			rejected_future = caller_thread.run(component.update)
			await caller_thread.run(lambda: None)
			closed_future.set_result(None)
			await stopping_future.aget_result(timeout=5)

			try:
				await rejected_future.aget_result(timeout=5)
			except RuntimeError:
				assert True
			else:
				assert False, 'Release must close update admission'

			assert events == ['update', 'exit', 'stop']
		finally:
			release_future.set_result(None)
			closed_future.set_result(None)
			await component.stop()

	# A cancelled remote update drains its execution and releases the admission lock.
	# ----------------------------------------------------------------------
	@classmethod
	async def _verify_cancelled_update(cls):
		entered_future = a.Future()
		exited_future  = a.Future()
		waiting_future = a.Future()

		class Component(a.Lifecycle):

			__thread__ = 'thread'  # Independent execution destination.

			thread = None  # Destination while active.

			async def __update__(self, wait):
				if wait:
					entered_future.set_result(None)
					try:
						await waiting_future
					finally:
						exited_future.set_result(None)
				return wait

		component     = Component()
		caller_thread = a.Thread.get_current()
		await component.start()
		update_future = caller_thread.run(component.update, True)

		try:
			await entered_future.aget_result(timeout=5)
			await caller_thread.run(update_future.acancel).aget_result(timeout=5)
			assert exited_future.is_done()
			assert update_future.status == a.Future.CANCELLED
			assert await caller_thread.run(component.update, False).aget_result(timeout=5) is False
		finally:
			waiting_future.set_result(None)
			await component.stop()

	# Run update acceptance through the native Core test system.
	# ----------------------------------------------------------------------
	@classmethod
	def test_update(cls):
		worker_thread = a.Thread()
		worker_thread.start()

		try:
			worker_thread.run(cls._verify_update).get_result(timeout=15)
			worker_thread.run(cls._verify_update_order).get_result(timeout=15)
			worker_thread.run(cls._verify_update_stop).get_result(timeout=15)
			worker_thread.run(cls._verify_update_cascade).get_result(timeout=15)
			worker_thread.run(cls._verify_update_restart).get_result(timeout=30)
			worker_thread.run(cls._verify_update_cancellation).get_result(timeout=15)
			worker_thread.run(cls._verify_cancelled_update).get_result(timeout=15)
		finally:
			worker_thread.stop()
