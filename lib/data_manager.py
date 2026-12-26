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
# membership and delivery to Resource; scoped ID collection to Tracker.
# ==============================================================================

import asyncio

from functools import partial
from threading import RLock
from weakref   import ref

from .singleton import Singleton
from .stream    import Stream
from .thread    import Thread


class DataManager(Singleton):

	ADDED   = 'added'
	REMOVED = 'removed'
	CHANGED = 'changed'

	_thread    = Thread(daemon=True)  # Shared observation destination, started on demand.
	_resources = {}                   # Active Resources keyed by legacy identity or weak Stream reference.
	_lock      = RLock()              # Serialize registration and retirement across source contexts.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Start source observation and return any initial change mapping.
	# ----------------------------------------------------------------------
	def _subscribe(self, ids):
		raise NotImplementedError

	# Let sources stop physical observation of IDs no longer needed.
	# ----------------------------------------------------------------------
	def _unsubscribe(self, ids):
		raise NotImplementedError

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

	# Release the source registration when its stream is no longer owned.
	# ----------------------------------------------------------------------
	@classmethod
	def _retire_stream(cls, reference):
		with DataManager._lock:
			resource = DataManager._resources.get(reference)

			if resource is not None:
				resource.unsubscribe()

	# Deliver a source batch on the stream's consuming event loop.
	# ----------------------------------------------------------------------
	@classmethod
	def _deliver_stream(cls, reference, read, position, once, changes):
		stream = reference()

		if stream is not None:
			try:
				is_removed = cls.REMOVED in changes.values()

				if read is None:
					stream(changes)
				elif not is_removed:
					data = read(binary=True, position=position[0])

					if data:
						stream(data)
						position[0] += len(data)

				if once or is_removed:
					stream.end()
			except Exception as error:
				stream.end(error)
				cls._retire_stream(reference)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Obtain the shared observation destination without starting another worker.
	# ----------------------------------------------------------------------
	@classmethod
	def get_thread(cls) -> Thread:
		DataManager._thread.start()

		return DataManager._thread

	# Transfer a file's values or change notifications through one passive stream.
	# ----------------------------------------------------------------------
	@classmethod
	def stream(
		cls,
		source,                # File carrier owning the data.
		once   : bool = False, # End after delivering the initial data.
		values : bool = True   # Deliver bytes rather than change dictionaries.
	) -> Stream:
		if hasattr(source, 'get_lib') and isinstance(source, source.get_lib().File):
			loop      = None if once else asyncio.get_running_loop()
			result    = Stream(bytes if values else dict)
			reference = ref(result) if once else ref(result, cls._retire_stream)
			read      = partial(source.get_lib().File.read, source) if values else None
			position  = [0]

			if once:
				cls._deliver_stream(reference, read, position, once, {source.get_path(): cls.ADDED})
			else:
				hash(reference)
				delivery = partial(cls._deliver_stream, reference, read, position, once)

				with DataManager._lock:
					resource = source.subscribe(partial(loop.call_soon_threadsafe, delivery))
					DataManager._resources[reference] = DataManager._resources.pop(resource)
		else:
			raise TypeError('Unsupported stream source')

		return result

	# Register a Resource and start observation of its IDs.
	# ----------------------------------------------------------------------
	@classmethod
	def subscribe(cls, resource):
		initial = {}

		with DataManager._lock:
			DataManager._resources[resource] = resource

			for manager in DataManager.__subclasses__():
				changes = manager()._subscribe(resource.observed_ids)

				if changes:
					initial.update(changes)

		if initial:
			resource.receive_updates(initial)

	# Unregister a Resource so sources can release unused observation.
	# ----------------------------------------------------------------------
	@classmethod
	def unsubscribe(cls, resource):
		with DataManager._lock:
			key = next((key for key, other in DataManager._resources.items() if other is resource), None)

			if key is not None:
				DataManager._resources.pop(key)
				unused_ids = resource.observed_ids.copy()

				for other in DataManager._resources.values():
					unused_ids.difference_update(other.observed_ids)

				if unused_ids:
					for manager in DataManager.__subclasses__():
						manager()._unsubscribe(unused_ids)

	# Deliver native source changes to every interested Resource.
	# ----------------------------------------------------------------------
	def receive_updates(
		self,
		changes  # Native source event batch; _match() returns the Resource changes dict.
	):
		with DataManager._lock:
			resources = tuple(DataManager._resources.values())

		for resource in resources:
			matched = self._match(resource.observed_ids, changes)

			if matched:
				resource.receive_updates(matched)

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
