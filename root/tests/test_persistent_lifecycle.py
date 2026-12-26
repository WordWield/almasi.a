# ==============================================================================
# TEST PERSISTENT LIFECYCLE
# ==============================================================================
# PURPOSE:
# Verify independent existence and ordered destruction through native Lifecycle.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Acceptance of the persistent lifecycle contract.
# Delegates: Runtime execution and stopping to Core.
# ==============================================================================

from asyncio import CancelledError

from almasi import a


class TestPersistentLifecycle(a.Tester):

	class Resource(a.PersistentLifecycle):

		value       = None   # Persistent contents independent of activation.
		active      = False  # Whether the runtime resource is acquired.
		fail_stop   = False  # Inject a release failure to verify destruction ordering.

		# Create persistent contents without acquiring runtime resources.
		# ----------------------------------------------------------------------
		async def __create__(self, name, *, value):
			self.value = (name, value)

		# Acquire the runtime only when persistent contents exist.
		# ----------------------------------------------------------------------
		async def __start__(self):
			assert self.value is not None
			self.active = True

		# Release the runtime without changing persistent contents.
		# ----------------------------------------------------------------------
		async def __stop__(self):
			self.active = False

			if not self.fail_stop:
				assert self.value is not None
			else:
				raise RuntimeError('release failed')

		# Destroy persistent contents only after runtime release.
		# ----------------------------------------------------------------------
		async def __destroy__(self):
			assert not self.active
			self.value = None

	# Verify independent creation, restart, destruction and failed release.
	# ----------------------------------------------------------------------
	@classmethod
	async def _exercise(cls):
		resource = cls.Resource()
		assert isinstance(resource, a.Lifecycle)
		assert await resource.create('resource', value=7) is None
		assert resource.value == ('resource', 7)
		assert not resource.active
		assert await resource.stop() is None

		lifetime_future = await resource.start()

		try:
			assert resource.active
			assert await resource.stop() is lifetime_future
			assert lifetime_future.is_done()
			assert resource.value == ('resource', 7)
			assert not resource.active

			lifetime_future = await resource.start()
			assert resource.active
			assert await resource.destroy() is None
			assert lifetime_future.is_done()
			assert resource.value is None
			assert not resource.active
		finally:
			await resource.stop()

		assert await resource.create('inactive', value=8) is None
		assert await resource.destroy() is None
		assert resource.value is None

		assert await resource.create('failure', value=9) is None
		lifetime_future    = await resource.start()
		resource.fail_stop = True

		try:
			await resource.destroy()
		except RuntimeError as error:
			assert str(error) == 'release failed'
			assert lifetime_future.status == a.Future.FAILED
			assert resource.value == ('failure', 9)
		else:
			assert False, 'A stop failure must prevent destruction'

		try:
			await resource.destroy()
		except RuntimeError as error:
			assert str(error) == 'release failed'
			assert resource.value == ('failure', 9)
		else:
			assert False, 'Repeated stop must not hide release failure'

	# Keep failed partial release separate from failed readiness.
	# ----------------------------------------------------------------------
	@classmethod
	async def _partial_failure(cls):
		class Partial(cls.Resource):

			async def __start__(self):
				await super().__start__()
				raise ValueError('startup failed')

			async def __stop__(self):
				assert not self._is_starting
				await super().__stop__()

		resource = Partial()
		await resource.create('partial', value=10)
		resource.fail_stop = True

		try:
			await resource.start()
		except RuntimeError as error:
			assert str(error) == 'release failed'
		else:
			assert False, 'Partial release failure must propagate'

		assert not resource._is_starting and not resource._is_running

		try:
			await resource.destroy()
		except RuntimeError as error:
			assert str(error) == 'release failed'
		else:
			assert False, 'Failed partial release must prevent destruction'

		assert resource.value == ('partial', 10)

	# Reject restart and destruction when release itself ends by cancellation.
	# ----------------------------------------------------------------------
	@classmethod
	async def _cancelled_release(cls):
		class Interrupted(cls.Resource):

			async def __stop__(self):
				cancelled_future = a.Future()
				cancelled_future.cancel()
				await cancelled_future

		resource = Interrupted()
		await resource.create('interrupted', value=11)
		lifetime_future = await resource.start()

		for operation in (resource.stop, resource.destroy, resource.start):
			try:
				await operation()
			except CancelledError:
				assert resource.value == ('interrupted', 11)
			else:
				assert False, 'Cancelled release must not permit reuse or destruction'

		assert lifetime_future.status == a.Future.CANCELLED

	# Execute the contract through the native runner and real Core Thread.
	# ----------------------------------------------------------------------
	@classmethod
	def test_persistent_lifecycle(cls):
		worker_thread = a.Thread()
		worker_thread.start()

		try:
			worker_thread.run(cls._exercise).get_result(timeout=10)
			worker_thread.run(cls._partial_failure).get_result(timeout=10)
			worker_thread.run(cls._cancelled_release).get_result(timeout=10)
		finally:
			worker_thread.stop()
