# ==============================================================================
# DATA MANAGER
# ==============================================================================
# PURPOSE:
# Unify source observation and deliver values through passive streams.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Resource registration, stream delivery, shared observation execution
# and tracking lifecycle fan-out.
# Delegates: Source observation and instrumentation to subclasses; observed
# membership to Resource; scoped ID collection to Tracker.
# ==============================================================================

import asyncio
import sys

from functools import partial
from threading import RLock
from weakref   import ref

from .file            import File
from .filesystem_item import FilesystemItem
from .resource        import Resource
from .singleton       import Singleton
from .stream          import Stream
from .thread          import Thread


class DataManager(Singleton):

	ADDED   = Resource.ADDED    # Canonical membership addition.
	REMOVED = Resource.REMOVED  # Canonical membership removal.
	CHANGED = Resource.CHANGED  # Canonical value change.

	_thread    = Thread(daemon=True)  # Shared observation destination, started on demand.
	_resources = {}                   # Resource and delivery pairs keyed by weak Stream references.
	_lock      = RLock()              # Serialize registration and retirement across source contexts.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Apply desired observation and report the requested initial identities.
	# ----------------------------------------------------------------------
	def _subscribe(self, ids, initial_ids, affected_ids):
		return None

	# Match native source events to observed IDs and return the Resource changes dict.
	# ----------------------------------------------------------------------
	def _match(self, ids, changes):
		raise NotImplementedError

	# Enable source-specific read interception when needed.
	# ----------------------------------------------------------------------
	def _start_read_tracking(self, record):
		return None

	# Release source-specific read interception when no longer needed.
	# ----------------------------------------------------------------------
	def _end_read_tracking(self):
		return None

	# Enable source-specific write interception when needed.
	# ----------------------------------------------------------------------
	def _start_write_tracking(self, record):
		return None

	# Release source-specific write interception when no longer needed.
	# ----------------------------------------------------------------------
	def _end_write_tracking(self):
		return None

	# Defer retirement when destruction or a closed loop interrupts another operation.
	# ----------------------------------------------------------------------
	@classmethod
	def _schedule_retirement(cls, reference):
		if not sys.is_finalizing():
			DataManager._thread.defer(cls._retire_stream, reference)

	# Release observation directly when its Stream ends or disappears.
	# ----------------------------------------------------------------------
	@classmethod
	def _retire_stream(cls, reference):
		if not sys.is_finalizing():
			with DataManager._lock:
				entry = DataManager._resources.pop(reference, None)
				if entry is not None:
					resource, _ = entry
					if not any(other is resource for other, _ in DataManager._resources.values()):
						resource.callback = None

					cls._update_observation(resource, resource.observed_ids, replacement=False)

	# Schedule or deliver a batch without retaining its consuming Stream.
	# ----------------------------------------------------------------------
	@classmethod
	def _deliver_stream(cls, reference, read, position, once, terminal, loop, changes):
		if loop is not None:
			try:
				loop.call_soon_threadsafe(
					cls._deliver_stream, reference, read, position, once, terminal, None, changes
				)
			except RuntimeError:
				cls._schedule_retirement(reference)
		else:
			stream = reference()
			if stream is not None:
				try:
					removed = terminal and cls.REMOVED in changes.values()
					if read is None:
						if changes:
							stream(changes)
					elif not removed:
						data = read(binary=True, position=position[0])
						if data:
							stream(data)
							position[0] += len(data)

					if once or removed:
						stream.end()
						if not once:
							cls._retire_stream(reference)
				except Exception as error:
					stream.end(error)
					if not once:
						cls._retire_stream(reference)

	# Derive physical observation solely from committed Resource membership.
	# ----------------------------------------------------------------------
	@classmethod
	def _update_observation(
		cls,
		resource,
		previous_ids = None,
		replacement  = True,
		reference    = None,
		once         = False
	):
		with DataManager._lock:
			ids = None if once else set().union(*(
				other.observed_ids for other, _ in DataManager._resources.values()
			))
			initial_ids  = resource.observed_ids if replacement else ()
			affected_ids = resource.observed_ids | frozenset(previous_ids or ())
			initial      = {}

			for manager in DataManager.__subclasses__():
				changes = manager()._subscribe(ids, initial_ids, affected_ids)
				if changes:
					initial.update(changes)

			if initial and not once:
				for key, (other, deliver) in tuple(DataManager._resources.items()):
					if other is resource and (reference is None or key is reference):
						deliver(initial)

		return initial

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Obtain the shared observation destination without starting another worker.
	# ----------------------------------------------------------------------
	@classmethod
	def get_thread(cls) -> Thread:
		DataManager._thread.start()

		return DataManager._thread

	# Transfer source values or changes through a single passive Stream.
	# ----------------------------------------------------------------------
	@classmethod
	def stream(
		cls,
		source,                # File, Directory or Resource to observe.
		once   : bool = False, # Complete after initial delivery.
		values : bool = True   # Deliver file bytes instead of changes.
	) -> Stream:
		if isinstance(source, (Resource, FilesystemItem)):
			terminal = isinstance(source, File)
			if terminal or not values:
				resource  = source if isinstance(source, Resource) else source.get_resource()
				loop      = None if once else asyncio.get_running_loop()
				result    = Stream(bytes if values else dict)

				if not once:
					cls.get_thread()

				reference = ref(result) if once else ref(result, cls._schedule_retirement)
				read      = partial(source.get_lib().File.read, source) if values else None
				delivery  = partial(cls._deliver_stream, reference, read, [0], once, terminal, loop)

				with DataManager._lock:
					if not once:
						hash(reference)
						DataManager._resources[reference] = resource, delivery
						resource.callback = cls._update_observation

					initial = cls._update_observation(resource, reference=reference, once=once)

				if once:
					delivery(initial)
			else:
				raise TypeError('Values require a File source')
		else:
			raise TypeError('Unsupported stream source')

		return result

	# Match each native batch once per Resource and publish to its consumers.
	# ----------------------------------------------------------------------
	def receive_updates(
		self,
		changes  # Native source batch interpreted by this adapter.
	):
		with DataManager._lock:
			resources = {}
			for resource, deliver in DataManager._resources.values():
				resources.setdefault(resource, []).append(deliver)

			for resource, deliveries in resources.items():
				matched = self._match(resource.observed_ids, changes)
				if matched:
					resource.receive_updates(matched)
					for deliver in deliveries:
						deliver(matched)

	# Notify every loaded source when a read tracking scope starts.
	# ----------------------------------------------------------------------
	@classmethod
	def start_read_tracking(cls, record):
		for manager in DataManager.__subclasses__():
			manager()._start_read_tracking(record)

	# Notify every loaded source when a read tracking scope ends.
	# ----------------------------------------------------------------------
	@classmethod
	def end_read_tracking(cls):
		for manager in DataManager.__subclasses__():
			manager()._end_read_tracking()

	# Notify every loaded source when a write tracking scope starts.
	# ----------------------------------------------------------------------
	@classmethod
	def start_write_tracking(cls, record):
		for manager in DataManager.__subclasses__():
			manager()._start_write_tracking(record)

	# Notify every loaded source when a write tracking scope ends.
	# ----------------------------------------------------------------------
	@classmethod
	def end_write_tracking(cls):
		for manager in DataManager.__subclasses__():
			manager()._end_write_tracking()
