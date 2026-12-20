# ==============================================================================
# LIFECYCLE
# ==============================================================================
# PURPOSE:
# Own the acquisition, serving and release of an asynchronous component.
# ==============================================================================

from .future import Future
from .module import Module
from .thread import Thread


class Lifecycle(Module):

	_lifetime = None   # Active execution, including resource release.
	_running  = False  # Whether startup has completed and serving is admitted.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	async def __start__(self, *args, **kwargs):
		'''Acquire resources; partial acquisition must be safe to release.'''

	async def __serve__(self):
		'''Remain active until the operation is cancelled.'''
		await Future()

	async def __stop__(self):
		'''Release acquired resources, including after incomplete startup.'''

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	async def _run(self, ready, args, kwargs):
		try:
			await self.__start__(*args, **kwargs)
			self._running = True
			ready.set_result(None)
			await self.__serve__()
		finally:
			self._running = False
			await self.__stop__()

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	async def start(self, *args, **kwargs) -> Future:
		if self._lifetime is not None and not self._lifetime.is_done():
			raise RuntimeError('Already running')

		ready    = Future()
		lifetime = Thread.get_current().run(self._run, ready, args, kwargs)
		self._lifetime = lifetime

		try:
			await Thread.__await_first__(ready, lifetime)
			if not ready.is_done():
				await lifetime
		except BaseException:
			try:
				await lifetime.acancel()
			finally:
				await Thread.__await_all__(lifetime, cancel_on_error=True)
			raise

		return lifetime

	async def stop(self) -> None:
		lifetime = self._lifetime

		if lifetime is not None and not lifetime.is_done():
			try:
				await lifetime.acancel()
			finally:
				await Thread.__await_all__(lifetime, cancel_on_error=True)

			if lifetime.status == Future.FAILED:
				await lifetime
