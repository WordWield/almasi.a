# ==============================================================================
# LIFECYCLE
# ==============================================================================
# PURPOSE:
# Own the acquisition, serving and release of an asynchronous component.
# ==============================================================================

import asyncio

from contextlib import AsyncExitStack

from .future import Future
from .lock   import Lock
from .module import Module
from .thread import Thread


class Lifecycle(Module):

	__children__ = None  # Name of the existing public owned collection, or None.

	_lifetime = None   # Active execution, including resource release.
	_running  = False  # Whether startup has completed and serving is admitted.
	_changed  = None   # Active composition's next membership change.
	_composition_lock = None  # Serialize acquisition, mutations and retirement.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	def __new__(cls, *args, **kwargs):
		instance = super().__new__(cls)

		if instance.__children__ is not None:
			instance._composition_lock = Lock()

		return instance

	# Start the declared composition, retaining only successful acquisitions.
	# ----------------------------------------------------------------------
	async def __start__(self, *args, **kwargs):
		if self.__children__ is not None:
			async with self._composition_lock:
				async with AsyncExitStack() as rollback:
					for child in self._get_children().values():
						await child.start()
						rollback.push_async_callback(child.stop)

					await self._check_children()
					self._changed = Future()
					rollback.pop_all()

	# Observe the live composition without retaining a second lifetime registry.
	# ----------------------------------------------------------------------
	async def __serve__(self):
		if self.__children__ is None:
			await Future()
		else:
			while True:
				async with self._composition_lock:
					await self._check_children()
					changed   = self._changed
					lifetimes = tuple(child._lifetime for child in self._get_children().values())

				await Thread.__await_first__(changed, *lifetimes)

	# Retire every acquired child even if another child's cleanup fails.
	# ----------------------------------------------------------------------
	async def __stop__(self):
		if self._changed is not None:
			async with self._composition_lock:
				self._changed = None

				async with AsyncExitStack() as stack:
					for child in self._get_children().values():
						stack.push_async_callback(child.stop)

	# Commit the domain publication before retiring the previous child.
	# ----------------------------------------------------------------------
	async def __publish_child__(self, name, child):
		children = self._get_children()

		if child is None:
			children.pop(name, None)
		else:
			children[name] = child

	# Replace or withdraw a child under the parent's composition lock.
	# ----------------------------------------------------------------------
	async def __set_child__(self, name, child):
		children = self._get_children()
		previous = children.get(name)

		if child is not None and (child is self or any(item is child for key, item in children.items() if key != name)):
			raise ValueError('Child is already registered')

		active    = self._changed is not None
		replacing = previous is not child
		starting  = active and replacing and child is not None

		if active:
			await self._check_children()

		if starting:
			await child.start()

		try:
			await self.__publish_child__(name, child)
		finally:
			if replacing:
				if children.get(name) is child:
					if active:
						self._changed.set_result(None)
						self._changed = Future()

						if previous is not None:
							await previous.stop()
				elif starting:
					await child.stop()

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	def _get_children(self):
		if self.__children__ is None:
			raise RuntimeError('Lifecycle has no owned collection')

		return getattr(self, self.__children__)

	async def _check_children(self):
		for name, child in self._get_children().items():
			lifetime = child._lifetime

			if lifetime is None or lifetime.is_done():
				if lifetime is not None and lifetime.status == Future.FAILED:
					await lifetime

				raise RuntimeError(f'Owned child terminated: {name}')

	async def _run(self, ready, args, kwargs):
		try:
			await self.__start__(*args, **kwargs)
			self._running = True
			ready.set_result(None)
			await self.__serve__()
		finally:
			self._running = False
			stopped = asyncio.create_task(self.__stop__())

			try:
				await asyncio.shield(stopped)
			except asyncio.CancelledError:
				await stopped
				raise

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

	# Admit one named child, acquiring it before publishing an active replacement.
	# ----------------------------------------------------------------------
	async def register(self, name: str, child: 'Lifecycle') -> None:
		if not isinstance(name, str) or not name:
			raise ValueError('Expected a nonempty child name')

		if not isinstance(child, Lifecycle):
			raise TypeError('Expected a Lifecycle')

		self._get_children()

		async with self._composition_lock:
			await self.__set_child__(name, child)

	# Withdraw one named child and await its actual release.
	# ----------------------------------------------------------------------
	async def unregister(self, name: str) -> None:
		children = self._get_children()

		async with self._composition_lock:
			if name in children:
				await self.__set_child__(name, None)
