# ==============================================================================
# FILE READ TRACKING
# ==============================================================================
# PURPOSE:
# Observe file reads without adding overhead to inactive namespace access.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Temporary properties, method interception and restoration.
# Delegates: Namespace cache ownership to A and Directory; ID collection to
# the supplied recording callable.
# ==============================================================================

import threading
from functools import partial, partialmethod

from almasi import a


class FileReadTracking(a.base.Installer):

	_tracking_lock       = threading.RLock()
	_read_tracking_count = 0
	_record              = None

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Distinguish data files from executable Python components.
	# ----------------------------------------------------------------------
	@staticmethod
	def _is_data_file(file):
		return isinstance(file, a.File) and not file.get_name().endswith('.py')

	# Find the supplying file of an existing realized namespace binding.
	# ----------------------------------------------------------------------
	@staticmethod
	def _get_cached_file(namespace, name):
		state = namespace.__dict__
		child = None

		if name in state.get('__cached_names__', ()):
			child = state['__children__'].get(name)

			if child is None and not isinstance(namespace, a.Directory):
				for layer in namespace.__instances__():
					child = layer.__children__.get(name)
					if child is not None: break

		return child if FileReadTracking._is_data_file(child) and not isinstance(child, a.Stream) else None

	# Return the cached value and report only file-backed bindings.
	# ----------------------------------------------------------------------
	@staticmethod
	def _read_cached(name, namespace):
		state = namespace.__dict__

		if name in state:
			result = state[name]
			record = FileReadTracking._record

			if record is not None:
				file = FileReadTracking._get_cached_file(namespace, name)

				if file is not None:
					record(file.get_path())
		else:
			raise AttributeError(name)

		return result

	# Preserve ordinary assignments when a descriptor shadows another face.
	# ----------------------------------------------------------------------
	@staticmethod
	def _set_cached(name, namespace, value):
		namespace.__dict__[name] = value

	# Preserve ordinary deletion of the underlying instance binding.
	# ----------------------------------------------------------------------
	@staticmethod
	def _delete_cached(name, namespace):
		if name in namespace.__dict__:
			del namespace.__dict__[name]
		else:
			raise AttributeError(name)

	# Intercept only class/name pairs backed by a discovered file.
	# ----------------------------------------------------------------------
	@classmethod
	def _install_descriptor(cls, namespace, name):
		owner = type(namespace)

		with cls._tracking_lock:
			if cls._record is not None and not any(name in vars(base) for base in owner.__mro__):
				if cls._get_cached_file(namespace, name) is not None:
					setattr(owner, name, property(
						partial(cls._read_cached, name),
						partial(cls._set_cached, name),
						partial(cls._delete_cached, name)
					))
					cls._descriptors.add((owner, name))

	# Discover newly realized file bindings without touching native cache hits.
	# ----------------------------------------------------------------------
	@staticmethod
	def _read_missing(namespace, name):
		read = FileReadTracking._directory_getattr if isinstance(namespace, a.Directory) else FileReadTracking._library_getattr

		result = read(namespace, name)
		FileReadTracking._install_descriptor(namespace, name)

		return result

	# Record raw reads and data loads, but not executable Python loads.
	# ----------------------------------------------------------------------
	@staticmethod
	def _read_file(file, name, method, *args, **kwargs):
		result = method(file, *args, **kwargs)
		record = FileReadTracking._record

		if record is not None and (name == 'read' or FileReadTracking._is_data_file(file)):
			record(file.get_path())

		return result

	# Discover native file read implementations without changing their owners.
	# ----------------------------------------------------------------------
	@classmethod
	def _file_types(cls, owner):
		yield owner
		for child in owner.__subclasses__():
			yield from cls._file_types(child)

	# Install file descriptors only while at least one read scope is active.
	# ----------------------------------------------------------------------
	@classmethod
	def _install(cls, record):
		with cls._tracking_lock:
			if cls._read_tracking_count == 0:
				cls._record            = record
				cls._descriptors       = set()
				cls._library_getattr   = type(a).__getattr__
				cls._directory_getattr = a.Directory.__getattr__
				cls._file_methods        = {(owner, name): vars(owner)[name] for owner in cls._file_types(a.File) for name in ('read', 'load') if name in vars(owner)}

				type(a).__getattr__      = cls._read_missing
				a.Directory.__getattr__ = cls._read_missing

				for (owner, name), method in cls._file_methods.items():
					setattr(owner, name, partialmethod(cls._read_file, name, method))

				for namespace in tuple(a.Directory.__namespace_faces__):
					for name in tuple(namespace.__cached_names__):
						cls._install_descriptor(namespace, name)

			cls._read_tracking_count += 1

	# Restore native lookup after the final active read scope.
	# ----------------------------------------------------------------------
	@classmethod
	def _uninstall(cls):
		with cls._tracking_lock:
			cls._read_tracking_count -= 1

			if cls._read_tracking_count == 0:
				cls._record = None

				type(a).__getattr__      = cls._library_getattr
				a.Directory.__getattr__ = cls._directory_getattr

				for (owner, name), method in cls._file_methods.items():
					setattr(owner, name, method)

				cls._file_methods.clear()

				for owner, name in cls._descriptors:
					delattr(owner, name)

				cls._descriptors.clear()
