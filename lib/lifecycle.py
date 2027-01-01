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

	__update__                = None   # Domain change applied within the active lifetime.
	__children__              = None   # Name of the public owned collection.
	__thread__                = None   # Name of the public dedicated execution destination.
	__thread_daemon__         = False  # Dedicated execution may outlive its caller.

	__parent__ = None  # Immediate owner assigned by Lifecycle registration.

	_lifetime_future  = None   # Complete owned execution.
	_ready_future     = None   # Readiness observation for the admitted startup.
	_stopped_future   = None   # Actual release operation, retained if release fails.
	_is_running       = False  # Ready until successful release.
	_admission_lock   = None   # Atomic lifetime selection across callers.
	_changed          = None   # Active composition's next membership change.
	_composition_lock = None   # Serialize composition changes and retirement.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Protect lifetime admission and any owned composition.
	# ----------------------------------------------------------------------
	def __new__(
		cls,
		*args,    # Subclass construction arguments.
		**kwargs  # Subclass keyword arguments.
	):
		instance = super().__new__(cls)

		instance._admission_lock   = Lock()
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
					try:
						await child.start()
					finally:
						if child._lifetime_future is not None:
							rollback.push_async_callback(child.stop)

				self._check_children()
				self._changed = Future()
				rollback.pop_all()

	# Release every acquired child in reverse order.
	# ----------------------------------------------------------------------
	async def __stop_children__(self):
		if self.__children__ is not None:
			async with self._composition_lock, AsyncExitStack() as stack:
				for child in self._get_children().values():
					stack.push_async_callback(child.stop)

				self._changed = None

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
			child is previous or (child is not self and child.__parent__ is None
				and all(item is not child for item in children.values()))
		)

		if is_available:
			is_active      = self._changed is not None
			is_replacement = previous is not child

			if is_active:
				self._check_children()

			try:
				if child is not None:
					child.__parent__ = self
					if is_active and is_replacement:
						await child.start()

				await Lifecycle._invoke(self.__publish_child__, name, child)
			finally:
				if is_replacement:
					is_published = children.get(name) is child
					retired      = previous if is_published else child

					if is_active and is_published:
						self._changed.set_result(None)
						self._changed = Future()

					if retired is not None:
						if is_active:
							await retired.stop()
						retired.__parent__ = None
		else:
			raise ValueError('Child is already registered')

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Cascade an operation on the component's execution destination.
	# ----------------------------------------------------------------------
	async def _cascade(self, operation, /, *args, **kwargs):
		owner_thread = getattr(self, self.__thread__) if self.__thread__ is not None else None

		if owner_thread is None or owner_thread is Thread.get_current():
			result = await Lifecycle._invoke(operation, *args, **kwargs)
		else:
			operation_future = owner_thread.run(partial(Lifecycle._invoke, operation, *args, **kwargs))

			try:
				result = await operation_future
			finally:
				await operation_future.acancel()

		return result

	# Mutate the owned composition under its existing lock.
	# ----------------------------------------------------------------------
	async def _change_child(self, name, child):
		children = self._get_children()

		async with self._composition_lock:
			if child is not None or name in children:
				await Lifecycle._invoke(self.__set_child__, name, child)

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
	async def _invoke(operation, /, *args, **kwargs):
		result = operation(*args, **kwargs)

		if isawaitable(result):
			result = await result

		return result

	# Derive acquisition from the admitted lifetime and its pending readiness.
	# ----------------------------------------------------------------------
	@property
	def _is_starting(self):
		return (self._ready_future is not None and not self._ready_future.is_done()
			and self._lifetime_future is not None and not self._lifetime_future.is_done()
			and self._stopped_future is None)

	# Wait for admitted updates before releasing owned resources.
	# ----------------------------------------------------------------------
	async def _release_lifetime(self):
		async with self._admission_lock:
			await Lifecycle._invoke(self.__stop__)

	# Publish readiness, serve the composition and release all acquired resources.
	# ----------------------------------------------------------------------
	async def _run(self, ready_future, args, kwargs):
		async with self._admission_lock:
			if self.__thread__ is not None:
				setattr(self, self.__thread__, Thread.get_current())

		try:
			await Lifecycle._invoke(self.__start__, *args, **kwargs)
			if self.__children__ is not None:
				self._check_children()

			self._is_running = True
			ready_future.set_result(None)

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
			self._stopped_future = stopped_future = asyncio.create_task(self._release_lifetime())

			try:
				await asyncio.shield(stopped_future)
			finally:
				try:
					await stopped_future
				finally:
					if self.__thread__ is not None:
						setattr(self, self.__thread__, None)

				self._is_running     = False
				self._stopped_future = None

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
		lifetime_future = self._lifetime_future
		ready_future    = self._ready_future

		if lifetime_future is None or lifetime_future.is_done():
			async with self._admission_lock:
				lifetime_future = self._lifetime_future

				if lifetime_future is None or lifetime_future.is_done():
					if self._stopped_future is not None:
						self._stopped_future.result()

					ready_future    = Future()
					operation       = partial(self._run, ready_future, args, kwargs)
					lifetime_future = (Thread.get_current().run(operation) if self.__thread__ is None
						else Thread(daemon=self.__thread_daemon__).start(operation))
					self._ready_future    = ready_future
					self._lifetime_future = lifetime_future
				else:
					ready_future = self._ready_future

		if not ready_future.is_done():
			await Thread.__await_first__(ready_future, lifetime_future)
			if not ready_future.is_done():
				await lifetime_future

		return lifetime_future

	# Return the same lifetime after cancellation and actual resource release.
	# ----------------------------------------------------------------------
	async def stop(self) -> Future | None:
		async with self._admission_lock:
			lifetime_future = self._lifetime_future

		if lifetime_future is not None:
			await lifetime_future.acancel()

			async with self._admission_lock:
				if lifetime_future is self._lifetime_future and self._stopped_future is not None:
					self._stopped_future.result()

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
				await self._cascade(self._change_child, name, child)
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
		await self._cascade(self._change_child, name, None)

	# Apply a domain change within the active lifetime.
	# ----------------------------------------------------------------------
	async def update(
		self,
		*args,    # Positional update arguments.
		**kwargs  # Keyword update arguments.
	) -> object:
		async with self._admission_lock:
			is_active = (
				self._is_running
				and self._stopped_future is None
				and self._lifetime_future.status == Future.ENGAGED
			)

			if is_active:
				if self.__update__ is not None:
					result = await self._cascade(self.__update__, *args, **kwargs)
				else:
					raise NotImplementedError('Lifecycle update is not supported')
			else:
				raise RuntimeError('Lifecycle is not active')

		return result
