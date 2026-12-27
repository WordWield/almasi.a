# ==============================================================================
# ALMASI LIBRARY
# ==============================================================================
# Build canonical libraries with inherited filesystem namespaces.
# ==============================================================================

import asyncio
import builtins
import copy
import logging
import os, sys
import re
import shutil

from types import SimpleNamespace

from almasi import _libraries

from .lib.imports              import Imports
from .lib.reflection           import Reflection
from .lib.reflection_meta      import ReflectionMeta
from .lib.module               import Module
from .lib.change_queue         import ChangeQueue
from .lib.module_meta          import ModuleMeta
from .lib.singleton            import Singleton
from .lib.reloadable           import Reloadable, ReloadableModule, ReloadableSingleton
from .lib.logger               import Logger
from .lib.string               import String
from .lib.data_manager         import DataManager
from .lib.resource             import Resource
from .lib.stream               import Stream
from .lib.streamer             import Streamer
from .lib.log                  import Log
from .lib.process              import Process
from .lib.future               import Future
from .lib.lock                 import Lock
from .lib.thread               import Thread
from .lib.lifecycle            import Lifecycle
from .lib.persistent_lifecycle import PersistentLifecycle
from .lib.filesystem_item      import FilesystemItem
from .lib.file                 import File
from .lib.directory            import Directory
from .lib.view                 import View
from .lib.module_view          import ModuleView
from .lib.plugin               import Plugin
from .lib.undefined            import Undefined
from .lib.dual                 import DualMethod, DualProperty
from .lib.timer                import Timer
from .lib.progress             import Progress
from .lib.tester               import Tester


_Libraries = getattr(_libraries, '_Libraries', None) or _libraries.Libraries


class AMeta(type):

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Create a library class from an absolute or source-relative path.
	# ----------------------------------------------------------------------
	def __new__(mcls, name, bases, namespace, plugins=None, is_created_using_extend=False):
		module_name  = namespace.get('__module__')
		module       = sys.modules[module_name]
		lib_file     = os.path.realpath(module.__file__)
		lib_path     = os.path.dirname(lib_file)
		path         = os.path.join(lib_path, 'root')
		plugins_path = os.path.join(lib_path, 'plugins')

		# Only the bootstrap A class may be declared directly.
		# ----------------------------------------------------------------------
		if not is_created_using_extend and (name, module_name) != ('A', 'almasi.a'):
			raise TypeError('Declare libraries with a.extend(), not a class declaration')

		if not os.path.exists(path):
			raise ValueError(f'Could not define class `{name}`. Path `{path}` does not exist')

		cls = super().__new__(mcls, name, bases, namespace)

		instance                  = object.__new__(cls)
		instance.__name__         = module_name
		if is_created_using_extend and module_name == '__main__':
			instance.__name__ = String.camel_to_snake(name)
		instance.__short_name__   = instance.__name__.rsplit('.', 1)[-1]
		instance.__spec__         = None
		instance.__children__     = {}
		instance.__cached_names__ = set()
		instance.__forks__       = {}

		# Keep dynamic namespace names out of the shared class key layout.
		# ----------------------------------------------------------------------
		instance.__dict__ = dict(instance.__dict__.items())
		Directory.__namespace_faces__.add(instance)

		Undefined.__lib__ = instance
		Imports.__lib__   = instance
		Tester.__lib__    = instance

		# Publish library name for import
		module.__dict__[instance.__name__] = instance
		sys.modules[instance.__name__]     = instance

		module.__dict__['UNDEFINED'] = Undefined

		cls.__path__     = path
		cls.__lib_file__ = lib_file
		cls.__lib_path__ = lib_path
		cls.__instance__ = instance
		cls.__PLUGINS__  = {}

		cls.Tester       = Tester
		cls.tester       = Tester

		setattr(cls, name, cls)   # Make class available for import via instance

		for plugin_cls_name in plugins or []:
			plugin_route = f'{instance.__name__}.plugins.{plugin_cls_name}'
			plugin_cls   = Imports.get_class(instance, plugin_cls_name, plugins_path, plugin_route)
			if plugin_cls is not None:
				cls.__PLUGINS__[plugin_cls_name] = plugin_cls(instance)

		return cls


class A(metaclass=AMeta, plugins=['Py', 'Json', 'Text', 'Bytes', 'Streams']):
	_CLASS_NAME_PATTERN = r'[A-Z][A-Za-z0-9_]*'  # Canonical class name token.

	ReflectionMeta      = ReflectionMeta       # Metaclass for shared declaration inspection and reflection.
	Reflection          = Reflection           # Declaration inspection for discovering signatures and metadata.
	ModuleMeta          = ModuleMeta           # Metaclass enforcing the native module construction contract.
	Module              = Module               # Base class for library-owned components.
	ChangeQueue         = ChangeQueue          # Batched change delivery for observable resources.
	Logger              = Logger               # Logging interface for reporting runtime events.
	Process             = Process              # Managed child execution with state and output.
	Future              = Future               # Operation results and execution completion waiting.
	Lock                = Lock                 # Exclusive synchronous and asynchronous ownership.
	Thread              = Thread               # Execution destination owning an OS thread and event loop.
	Lifecycle           = Lifecycle            # Shared asynchronous acquisition, serving and release.
	PersistentLifecycle = PersistentLifecycle  # Creation and destruction independent of activation.
	DataManager         = DataManager          # Shared data operations for resource implementations.
	Resource            = Resource             # Observable resource interface for tracking changes.
	Stream              = Stream               # Passive typed channel for one asynchronous consumer.
	Streamer            = Streamer             # Singleton transforming typed streams element by element.
	Log                 = Log                  # Persistent log for recording ordered events.
	FilesystemItem      = FilesystemItem       # Shared filesystem identity and operations for carriers.
	File                = File                 # File carrier for loading and accessing stored content.
	Directory           = Directory            # Directory carrier for resolving namespace children.
	View                = View                 # Observable collection for tracking membership changes.
	ModuleView          = ModuleView           # Live module collection for discovering component changes.
	Plugin              = Plugin               # Extension base for interpreting and resolving resources.
	Singleton           = Singleton            # Base class for one canonical instance per component.
	Reloadable          = Reloadable           # Shared reload behavior for live components.
	ReloadableModule    = ReloadableModule     # Module base supporting live replacement.
	ReloadableSingleton = ReloadableSingleton  # Singleton base supporting live replacement.
	Imports             = Imports              # Module loading with preserved library ownership.
	Undefined           = Undefined            # Sentinel type for distinguishing missing values.
	String              = String               # Shared string transformations for naming and text.
	Timer               = Timer                # Accumulated timing measurements for performance analysis.
	Progress            = Progress             # Progress reporting for visible operation status.

	stream        = staticmethod(DataManager.stream)     # Stream data through the common observation owner.
	await_all     = staticmethod(Thread.__await_all__)    # Direct alias for collective execution completion.
	await_first   = staticmethod(Thread.__await_first__)  # Direct alias for first execution completion.
	cancel_all    = staticmethod(Thread.__cancel_all__)   # Cancel a group and wait for actual completion.
	run_in_thread = staticmethod(Thread.run_in_thread)    # Run once on an owned temporary worker.
	sleep         = staticmethod(asyncio.sleep)           # Suspend only the current asynchronous execution.

	__app__      = None  # Active application selected by the entry module.
	__fallback__ = None  # Optional namespace for unresolved public attributes.

	dual_method   = DualMethod    # Descriptor for methods usable on classes and instances.
	dual_property = DualProperty  # Descriptor for properties usable on classes and instances.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Resolve native components first, then delegate missing public attributes.
	# ----------------------------------------------------------------------
	def __getattr__(self, name):
		value   = None
		is_fork = self._is_fork()

		for instance in self.__instances__():
			owner = self if is_fork else instance
			value = owner.__children__.get(name)

			if value is None:
				value = owner.__resolve__(name, instance.__path__, self.__name__, source_lib=owner)
				if value is not None:
					owner.__children__[name] = value

			if value is not None:
				break

		if value is not None:
			result = Directory._namespace_value(value)
			self.__dict__[name] = result
			self.__cached_names__.add(name)
		else:
			result = self._get_decorator(name)

			if result is None:
				if self.__fallback__ is not None and not name.startswith('_'):
					result = getattr(self.__fallback__, name)
				else:
					raise AttributeError(f'Library `{self.__name__}` has no attribute `{name}`')

		return result

	# Resolve a named fork without changing the canonical Python import.
	# ----------------------------------------------------------------------
	def __getitem__(self, name):
		result = self if name == 'default' else self.__forks__[name]
		return result

	# String representation
	# ----------------------------------------------------------------------
	def __repr__(self):
		return f'<Library `{self.__name__}`>'

	# Discover only the components supplied by this library's own root.
	# ----------------------------------------------------------------------
	def __iter__(self):
		return Directory(self, self.__path__, self.__name__)._iter_members((self.__path__,))

	# Iterate from this library through its inherited layers.
	# ----------------------------------------------------------------------
	def __instances__(self):
		yield self
		for cls in type(self).__mro__[1:-1]:
			yield cls.__instance__

	# Resolve using the existing plugin order.
	# source_lib owns the file; the selected plugin may belong to another library.
	# ----------------------------------------------------------------------
	def __resolve__(self, name, parent_path, parent_route, source_lib):
		value = None
		path  = os.path.realpath(os.path.join(parent_path, name))

		if name == '__pycache__' or (parent_path == self.__path__ and name in ['test', 'test.py']):
			value = None
		elif os.path.isdir(path):
			value = Directory(self, path, f'{parent_route}.{name}')
		else:
			for instance in self.__instances__():
				for plugin_name, plugin in instance.__PLUGINS__.items():
					value = plugin(name, parent_path, parent_route, source_lib=source_lib)
					if value is not None: break
				if value is not None: break
		return value

	# Terminate the process if an essential infrastructure operation fails.
	# ----------------------------------------------------------------------
	@staticmethod
	def __succeed_or_fail__(operation, *args):
		try:
			operation(*args)
		except BaseException:
			try:
				logging.critical('Infrastructure operation failed', exc_info=True)
			finally:
				os._exit(1)

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Expose a declared decorator without duplicating its namespace binding.
	# ----------------------------------------------------------------------
	def _get_decorator(self, name):
		result = None

		if name != 'decorators' and name.isidentifier() and not name.startswith('_'):
			class_name = self.String.snake_to_camel(name)

			if self.String.camel_to_snake(class_name) == name:
				directory = getattr(self, 'decorators', None)

				if isinstance(directory, Directory):
					carrier = directory.__resolve__(class_name)

					if isinstance(carrier, File) and carrier.get_name().endswith('.py'):
						candidate = getattr(directory, class_name)

						if isinstance(candidate, type) and issubclass(candidate, A.__instance__.base.Decorator):
							result = candidate

		return result

	# Distinguish a detached runtime fork from the canonical library face.
	# ----------------------------------------------------------------------
	def _is_fork(self):
		return '__fork_source__' in self.__dict__

	# Copy only ordinary configuration, not realized components or functions.
	# ----------------------------------------------------------------------
	def _is_fork_setting(self, name, value):
		return (
			not name.startswith('_')
			and name not in self.__cached_names__
			and not callable(value)
		)

	# Recognize the library imports that must stay within this fork.
	# ----------------------------------------------------------------------
	def _is_fork_import(self, name, level):
		return level == 0 and name.partition('.')[0] in self.__fork_import_names__

	# Resolve imports within this fork's module globals, preserving normal imports.
	# ----------------------------------------------------------------------
	def _fork_import(self, name, globals=None, locals=None, fromlist=(), level=0):
		if self._is_fork_import(name, level):
			result = self
			for part in name.split('.')[1:]:
				result = getattr(result, part)

			if not fromlist:
				result = self
		else:
			result = builtins.__import__(name, globals, locals, fromlist, level)

			# Resolve canonical Almasi from-list imports against this fork.
			# ----------------------------------------------------------------------
			fork_names = {
				part for part in fromlist or ()
				if name == 'almasi' and level == 0
				and f'almasi.{part}' in self.__fork_import_names__
			}

			if fork_names:
				result = SimpleNamespace(**{
					part: self if part in fork_names else getattr(result, part)
					for part in fromlist
				})

		return result

	# Validate simple fork names without reserving filesystem routes.
	# ----------------------------------------------------------------------
	def _is_valid_fork_name(self, name):
		return isinstance(name, str) and name not in ('', 'default')

	# Check whether extend() was called from the Python entry module.
	# ----------------------------------------------------------------------
	def _is_main(self):
		return sys._getframe(2).f_globals['__name__'] == '__main__'

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Make Core's data source available before subscriptions and tracking.
	# ----------------------------------------------------------------------
	def start(self):
		self.services.FileManager

	# Recognize an unqualified class name in the canonical Almasi namespace.
	# ----------------------------------------------------------------------
	@staticmethod
	def is_class_name(name: str) -> bool:
		return re.fullmatch(A._CLASS_NAME_PATTERN, name) is not None

	# Extend the namespace through an explicit, canonical library name.
	# Initialization belongs to the caller after extend() returns.
	# ----------------------------------------------------------------------
	def extend(self, name, plugins=None):
		caller      = sys._getframe(1).f_globals
		module_name = caller['__name__']
		module      = sys.modules[module_name]
		is_main     = self._is_main()
		source_name = module_name.rsplit('.', 1)[-1]

		if not _Libraries.is_valid_name(name):
			raise ValueError(f'Invalid library name: `{name}`')

		if not is_main and source_name not in (name, '_' + name):
			raise ValueError(f'Library `{name}` must match its Python module name')

		full_name         = name if is_main else module_name
		is_name_available = full_name not in sys.modules or sys.modules[full_name] is module

		if not is_name_available:
			raise ValueError(f'Library `{full_name}` is already published')

		library_class = type(type(self))(
			self.String.snake_to_camel(name),
			(type(self),),
			{'__module__' : module_name},
			plugins                 = plugins,
			is_created_using_extend = True
		)

		if is_main:
			app  = library_class.__instance__
			path = app.join('processes')

			if os.path.exists(path):
				shutil.rmtree(path)

			A.__app__ = app

		return library_class.__instance__

	# Create a fresh runtime namespace without publishing a Python library.
	# Source files and compiled code are shared; loaded classes and state are not.
	# ----------------------------------------------------------------------
	def fork(self, name):
		if not self._is_valid_fork_name(name):
			raise ValueError(f'Invalid fork name: {name}')

		if name in self.__forks__:
			raise ValueError(f'Fork `{name}` already exists')

		fork = object.__new__(type(self))

		# Copy ordinary configuration without carrying resolved classes or services.
		# ----------------------------------------------------------------------
		for key, value in self.__dict__.items():
			if self._is_fork_setting(key, value):
				fork.__dict__[key] = copy.deepcopy(value)

		fork.__name__         = self.__name__
		fork.__short_name__   = self.__short_name__
		fork.__spec__         = None
		fork.__fork_source__  = self
		fork.__fork_name__    = name

		fork.__forks__        = {}
		fork.__children__     = {}
		fork.__cached_names__ = set()
		fork.__PLUGINS__      = {key: type(plugin)(fork) for key, plugin in self.__PLUGINS__.items()}

		# Localize imports of this library and inherited libraries at load time.
		# Other Python imports retain their ordinary process-wide meaning.
		# ----------------------------------------------------------------------
		fork.__fork_import_names__ = {
			instance.__name__ for instance in fork.__instances__()
			if instance is not A.__instance__
		}

		fork.__fork_builtins__ = builtins.__dict__.copy()
		fork.__fork_builtins__['__import__'] = fork._fork_import

		# A fork has the same dynamic namespace contract as its canonical face.
		# ----------------------------------------------------------------------
		fork.__dict__ = dict(fork.__dict__.items())
		Directory.__namespace_faces__.add(fork)
		self.__forks__[name] = fork

		return fork

	# Join relative paths without mutating the library root.
	# ----------------------------------------------------------------------
	def join(self, *parts):
		return Directory(self, self.__path__, self.__name__).join(*parts)

	# Create directories relative to the library root.
	# ----------------------------------------------------------------------
	def mkdir(self, *parts):
		return Directory(self, self.__path__, self.__name__).mkdir(*parts)

	# Read an exact filename through the root namespace.
	# ----------------------------------------------------------------------
	def load(self, name):
		return Directory(self, self.__path__, self.__name__).load(name)

	# Read the physical content of an exact root filename.
	# ----------------------------------------------------------------------
	def read(self, name, binary=False):
		return Directory(self, self.__path__, self.__name__).read(name, binary)

	# Create or resolve a named file in the library root.
	# ----------------------------------------------------------------------
	def touch(
		self,
		name : str  # Filename including its registered extension.
	) -> File:
		return Directory(self, self.__path__, self.__name__).touch(name)

	# Write a file into the library root.
	# ----------------------------------------------------------------------
	def save(self, name, value):
		Directory(self, self.__path__, self.__name__).save(name, value)

	# Store physical text or bytes at an exact root filename.
	# ----------------------------------------------------------------------
	def write(self, name, data):
		Directory(self, self.__path__, self.__name__).write(name, data)

	# Copy file bytes into the library root.
	# ----------------------------------------------------------------------
	def copy(self, name, source):
		Directory(self, self.__path__, self.__name__).copy(name, source)

	# Create symlink
	# ----------------------------------------------------------------------
	def link(self, name, path):
		Directory(self, self.__path__, self.__name__).link(name, path)


A.__instance__.start()
