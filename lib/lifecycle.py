# ==============================================================================
# LIFECYCLE
# ==============================================================================
# PURPOSE:
# Own acquisition, serving and release of a component and its composition.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Readiness, composition changes and ordered resource retirement.
# Delegates: Execution, observation and cancellation to Thread and Future.
# Contract: Successful stop() guarantees that all owned children have stopped.
# Subclasses must release their own runtime resources on stop and propagate
# any release failure.
# ==============================================================================

import asyncio
from contextlib import AsyncExitStack
from functools  import partial
from inspect    import isawaitable

from .future import Future
from .lock   import Lock
from .module import Module
from .thread import Thread


class Lifecycle(Module):

	__children__ = None  # Name of the public owned collection.
	__thread__   = None  # Name of the public dedicated execution destination.

	_lifetime_future  = None   # Complete owned execution.
	_running          = False  # Readiness and serving admission.
	_changed          = None   # Active composition's next membership change.
	_composition_lock = None   # Serialize composition changes and retirement.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Allocate mutual exclusion only for components owning a composition.
	# ----------------------------------------------------------------------
	def __new__(
		cls,
		*args,    # Subclass construction arguments.
		**kwargs  # Subclass keyword arguments.
	):
		instance = super().__new__(cls)

		instance._composition_lock = Lock() if cls.__children__ is not None else None

		return instance

	# Acquire the component's declared composition by default.
	# ----------------------------------------------------------------------
	async def __start__(self, *args, **kwargs):
		await self.__start_children__()

	# Release the component's declared composition by default.
	# ----------------------------------------------------------------------
	async def __stop__(self):
		await self.__stop_children__()

	# Acquire the declared children and roll back partial acquisition.
	# ----------------------------------------------------------------------
	async def __start_children__(self):
		if self.__children__ is not None:
			async with self._composition_lock, AsyncExitStack() as rollback:
				for child in self._get_children().values():
					await child.start()
					rollback.push_async_callback(child.stop)

				self._check_children()
				self._changed = Future()
				rollback.pop_all()

	# Release every acquired child in reverse order.
	# ----------------------------------------------------------------------
	async def __stop_children__(self):
		if self._changed is not None:
			async with self._composition_lock, AsyncExitStack() as stack:
				self._changed = None

				for child in self._get_children().values():
					stack.push_async_callback(child.stop)

	# Observe the composition or remain passive until cancellation.
	# ----------------------------------------------------------------------
	def __serve__(self):
		return self._observe_children() if self.__children__ is not None else Future()

	# Commit a change to the sole authoritative named collection.
	# ----------------------------------------------------------------------
	def __publish_child__(self, name, child):
		children = self._get_children()

		if child is None:
			children.pop(name, None)
		else:
			children[name] = child

	# Acquire before publication and retire after withdrawal or failed publication.
	# ----------------------------------------------------------------------
	async def __set_child__(self, name, child):
		children = self._get_children()
		previous = children.get(name)

		is_available = child is None or (
			child is not self and all(item is not child for key, item in children.items() if key != name)
		)

		if is_available:
			is_active      = self._changed is not None
			is_replacement = is_active and previous is not child

			if is_active:
				self._check_children()

				if is_replacement and child is not None:
					await child.start()

			try:
				await Lifecycle._invoke(self.__publish_child__, name, child)
			finally:
				if is_replacement:
					is_published = children.get(name) is child
					retired      = previous if is_published else child

					if is_published:
						self._changed.set_result(None)
						self._changed = Future()

					if retired is not None:
						await retired.stop()
		else:
			raise ValueError('Child is already registered')

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Mutate the declared composition on its dedicated destination when present.
	# ----------------------------------------------------------------------
	async def __change_child(self, name, child):
		owner_thread = getattr(self, self.__thread__) if self.__thread__ is not None else None

		if owner_thread is None or owner_thread is Thread.get_current():
			children = self._get_children()

			async with self._composition_lock:
				if child is not None or name in children:
					await Lifecycle._invoke(self.__set_child__, name, child)
		else:
			mutation_future = owner_thread.run(self.__change_child, name, child)

			try:
				await mutation_future
			finally:
				await mutation_future.acancel()

	# Resolve the existing named composition.
	# ----------------------------------------------------------------------
	def _get_children(self):
		if self.__children__ is not None:
			result = getattr(self, self.__children__)
		else:
			raise RuntimeError('Lifecycle has no owned collection')

		return result

	# Propagate any unexpected termination of a still-owned child.
	# ----------------------------------------------------------------------
	def _check_children(self):
		for name, child in self._get_children().items():
			lifetime_future = child._lifetime_future

			if lifetime_future is None or lifetime_future.is_done():
				if lifetime_future is not None and lifetime_future.status == Future.FAILED:
					lifetime_future.get_result()
				else:
					raise RuntimeError(f'Owned child terminated: {name}')

	# Observe current lifetimes without maintaining another registry.
	# ----------------------------------------------------------------------
	async def _observe_children(self):
		while True:
			async with self._composition_lock:
				self._check_children()
				changed          = self._changed
				lifetime_futures = tuple(child._lifetime_future for child in self._get_children().values())

			await Thread.__await_first__(changed, *lifetime_futures)

	# Execute synchronous and asynchronous domain hooks on their owning Thread.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _invoke(operation, *args, **kwargs):
		result = operation(*args, **kwargs)

		if isawaitable(result):
			await result

	# Publish readiness, serve the composition and release all acquired resources.
	# ----------------------------------------------------------------------
	async def _run(self, ready, args, kwargs):
		if self.__thread__ is not None:
			setattr(self, self.__thread__, Thread.get_current())

		try:
			await Lifecycle._invoke(self.__start__, *args, **kwargs)
			if self.__children__ is not None:
				self._check_children()

			self._running = True
			ready.set_result(None)

			if self.__children__ is None or type(self).__serve__ is Lifecycle.__serve__:
				await Lifecycle._invoke(self.__serve__)
			else:
				done, _ = await Thread.__await_first__(
					Lifecycle._invoke(self.__serve__), self._observe_children(),
					cancel_on_error=True, cancel_others=True
				)

				for future in done:
					if future.status == Future.FAILED:
						await future
		finally:
			self._running = False
			stopped       = asyncio.create_task(Lifecycle._invoke(self.__stop__))

			try:
				await asyncio.shield(stopped)
			finally:
				try:
					await stopped
				finally:
					if self.__thread__ is not None:
						setattr(self, self.__thread__, None)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Start on the inherited or dedicated destination and await readiness.
	# ----------------------------------------------------------------------
	async def start(
		self,
		*args,    # Positional acquisition arguments.
		**kwargs  # Keyword acquisition arguments.
	) -> Future:
		if self._lifetime_future is None or self._lifetime_future.is_done():
			ready           = Future()
			operation       = partial(self._run, ready, args, kwargs)
			lifetime_future = (Thread.get_current().run(operation) if self.__thread__ is None
				else Thread().start(operation))

			self._lifetime_future = lifetime_future
			await Thread.__await_first__(ready, lifetime_future, cancel_on_error=True)

			if not ready.is_done():
				await lifetime_future
		else:
			raise RuntimeError('Already running')

		return lifetime_future

	# Return the same lifetime after cancellation and actual resource release.
	# ----------------------------------------------------------------------
	async def stop(self) -> Future | None:
		lifetime_future = self._lifetime_future

		if lifetime_future is not None and not lifetime_future.is_done():
			await lifetime_future.acancel()

			if lifetime_future.status == Future.FAILED:
				await lifetime_future

		return lifetime_future

	# Admit a named component before replacing the previous one.
	# ----------------------------------------------------------------------
	async def register(
		self,
		name  : str,         # Public collection key.
		child : 'Lifecycle'  # Exclusively owned component.
	) -> None:
		if isinstance(name, str) and name:
			if isinstance(child, Lifecycle):
				await self.__change_child(name, child)
			else:
				raise TypeError('Expected a Lifecycle')
		else:
			raise ValueError('Expected a nonempty child name')

	# Withdraw a named child and await its actual retirement.
	# ----------------------------------------------------------------------
	async def unregister(
		self,
		name : str  # Public collection key to withdraw.
	) -> None:
		await self.__change_child(name, None)
