# ==============================================================================
# TEST LIFECYCLE
# ==============================================================================
# PURPOSE:
# Verify canonical readiness, actual retirement and cancellation.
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
		thread    = a.Thread.get_current()
		starting  = thread.run(component.start)
		await entered
		assert not starting.is_done()
		release.set_result(None)
		lifetime = await starting
		assert not lifetime.is_done()

		try:
			await component.start()
		except RuntimeError:
			assert not lifetime.is_done()
		else:
			assert False, 'Concurrent start must fail'

		await lifetime.acancel()
		assert closed.is_done()
		assert lifetime.status == a.Future.CANCELLED
		await component.stop()

		lifetime = await component.start()
		await component.stop()
		assert lifetime.is_done()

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
			worker.run(cls._failure).get_result(timeout=10)
		finally:
			worker.stop()
