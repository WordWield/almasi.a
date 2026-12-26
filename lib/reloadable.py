# ==============================================================================
# RELOADABLE
# ==============================================================================
# PURPOSE:
# Observe source changes and notify consumers of live instances.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Class replacement and its source observation lifecycle.
# Delegates: Source observation and delivery to DataManager.
# ==============================================================================

import gc
import logging
import os
import sys
import types

from .data_manager import DataManager
from .imports      import Imports
from .module       import Module
from .module_meta  import ModuleMeta
from .singleton    import Singleton


class ReloadableMeta(ModuleMeta):

	# Give every concrete class independent source observation state.
	# ----------------------------------------------------------------------
	def __new__(
		mcls,
		name,       # Class name.
		bases,      # Direct base classes.
		namespace,  # Class body namespace.
		**kwargs    # Class creation options.
	):
		namespace['_self_reload_future'] = None
		return super().__new__(mcls, name, bases, namespace, **kwargs)

	# Notify opt-in lifecycle listeners only after instance initialization.
	# ----------------------------------------------------------------------
	def __call__(cls, *args, **kwargs):
		instance = super().__call__(*args, **kwargs)

		if not instance.__dict__.get('_reloadable_loaded', False):
			instance.__dict__['_reloadable_loaded'] = True
			Reloadable._notify(instance)

		return instance


class Reloadable:

	_self_reload_future = None  # Own the execution observing this class's source.

	# ==========================================================================
	# PRIVATE METHODS
	# ==========================================================================

	# Replace source-backed behavior while keeping live object identity and state.
	# Invoke at a quiescent execution boundary; in-flight methods are not tracked.
	# ----------------------------------------------------------------------
	@classmethod
	def __reload__(cls, commit=None):
		if cls.__dict__.get('__has_own_module__', False) and isinstance(cls, ModuleMeta):
			key    = cls.__dict__.get('__original_module__', cls.__module__)
			module = sys.modules.get(key)
			path   = os.path.realpath(module.__file__) if module is not None else os.path.realpath(key)

			if module is not None and module.__dict__.get(cls.__name__) is cls:
				fresh = cls.__lib__.Imports.prepare_module(cls.__lib__, path, cls.__route__)
				new   = fresh.__dict__.get(cls.__name__)

				if isinstance(new, ModuleMeta) and new.__bases__ == cls.__bases__:
					instances   = [item for item in gc.get_objects() if type(item) is cls]
					descendants = [child for child in type.__subclasses__(cls) if isinstance(child, ModuleMeta)]
					switched    = []
					rebased     = []

					try:
						for instance in instances:
							object.__setattr__(instance, '__class__', new)
							switched.append(instance)

						# Existing children retain their class identity and super() chain.
						# --------------------------------------------------------------
						for child in descendants:
							bases = child.__bases__
							type.__setattr__(child, '__bases__', tuple(new if base is cls else base for base in bases))
							rebased.append((child, bases))

						if commit is not None:
							commit(cls, new)
					except Exception:
						for child, bases in reversed(rebased):
							type.__setattr__(child, '__bases__', bases)

						for instance in switched:
							object.__setattr__(instance, '__class__', cls)

						raise

					# Discard cached signatures after successful class replacement.
					# --------------------------------------------------------------
					cls.__signatures__.clear()
					new.__signatures__.clear()

					pending = list(descendants)

					while pending:
						child = pending.pop()
						child.__signatures__.clear()
						pending.extend(type.__subclasses__(child))

					# Transfer source observation to the replacement class.
					# --------------------------------------------------------------
					new._self_reload_future = cls._self_reload_future
					cls._self_reload_future = None

					if '__reload_callback__' in cls.__dict__:
						new.__reload_callback__ = cls.__reload_callback__

					sys.modules[key] = fresh
					directory = cls.__lib__.Directory(
						cls.__lib__,
						os.path.dirname(path),
						cls.__route__.rsplit('.', 1)[0]
					)
					directory.invalidate(
						os.path.basename(path),
						local = cls.__lib__.__dict__.get('__fork_source__') is not None
					)
					result = new
				else:
					raise TypeError(f'Incompatible replacement class: {cls.__route__}')
			else:
				raise RuntimeError(f'Source module is not current: {cls.__route__}')
		else:
			raise TypeError(f'Hot reload requires a source-backed a.Module: {cls.__name__}')

		return result

	# Observe the source and return the current loaded value after initial delivery.
	# ----------------------------------------------------------------------
	@classmethod
	def __on_load__(
		cls,
		file  # Python source carrier.
	):
		cls._observe_reload(file)

		class_module_key = cls.__dict__.get('__original_module__', cls.__module__)
		cls              = sys.modules[class_module_key].__dict__[cls.__name__]

		result = cls.__instance__ if issubclass(cls, Singleton) else cls

		return result

	# Start the source consumer and retain the synchronous initial revision check.
	# ----------------------------------------------------------------------
	@classmethod
	def _observe_reload(cls, file):
		with Imports._source_lock:
			if cls._self_reload_future is None:
				key = cls.__dict__.get('__original_module__', cls.__module__)
				cls._self_reload_future = DataManager.get_thread().run(
					Reloadable._reload_if_changed, file, key, cls.__name__
				)
				try:
					cls._reload_source()
				except Exception:
					logging.exception('Reloadable source update failed: %s', cls.__route__)

	# Reload the current class or release observation of its removed source.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _reload_if_changed(file, module_key, class_name):
		async for changes in DataManager.stream(file, values=False):
			removed = DataManager.REMOVED in changes.values() or not os.path.exists(file.get_path())
			try:
				current = sys.modules[module_key].__dict__[class_name]
				current._reload_source(removed=removed)
				if removed:
					break
			except Exception:
				logging.exception('Reloadable source update failed: %s', class_name)
			finally:
				current = None

	# Apply a source revision once, regardless of which observer requests it.
	# ----------------------------------------------------------------------
	@classmethod
	def _reload_source(cls, removed=False):
		with Imports._source_lock:
			key     = cls.__dict__.get('__original_module__', cls.__module__)
			module  = sys.modules[key]
			current = module.__dict__[cls.__name__]
			path    = os.path.realpath(module.__file__)

			if removed:
				current._self_reload_future = None
			elif os.path.getmtime(path) != current.__mtime__:
				target = current.__instance__ if issubclass(current, Singleton) else current
				fresh  = target.__reload__()
				current = type(fresh) if isinstance(fresh, Singleton) else fresh

				for instance in gc.get_objects():
					if type(instance) is current:
						Reloadable._notify(instance)

		return current

	# Report an instance to its nearest inherited callback.
	# ----------------------------------------------------------------------
	@classmethod
	def _notify(cls, instance):
		callback = getattr(type(instance), '__reload_callback__', None)
		if callback is not None:
			try:
				callback(instance)
			except Exception:
				logging.exception('Reloadable callback failed')

	# ==========================================================================
	# FRAMEWORK METHODS
	# ==========================================================================

	# Set the sole callback for this class and its inheriting subclasses.
	# ----------------------------------------------------------------------
	@classmethod
	def __on_reload__(cls, callback):
		if not callable(callback):
			raise TypeError('Reload callback must be callable')

		cls.__reload_callback__ = callback


class ReloadableModule(Reloadable, Module, metaclass=ReloadableMeta):
	pass


class ReloadableSingleton(Reloadable, Singleton, metaclass=ReloadableMeta):
	# Keep the initialized singleton and its instance-owned initializer.
	# ----------------------------------------------------------------------
	def __reload__(self):
		fresh = super().__reload__()

		fresh.__instance__ = self
		self.__dict__['_initialize'] = getattr(fresh, 'initialize', None)
		self.__dict__['initialize']  = types.MethodType(fresh._initialize, self)

		return self

