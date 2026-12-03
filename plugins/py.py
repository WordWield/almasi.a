# ==============================================================================
# PYTHON PLUGIN
# ==============================================================================
# PURPOSE:
# Load Python components and replace changed source through their own lifecycle.
# ==============================================================================

import os
import sys
from functools import partial

from almasi import a


class Py(a.Plugin):

	EXTENSIONS = ['py']  # Python source files containing Almasi classes.

	# Resolve a source filename and its corresponding Almasi class name.
	# ----------------------------------------------------------------------
	def __resolve__(self, name, parent_path, parent_route):
		path       = None
		class_name = None
		route      = None

		# bar.py /mypath/foo a
		# - - - - - - - - - - - - - - - - - - - - 
		try_path = os.path.join(parent_path, name)
		if os.path.isfile(try_path) and os.path.splitext(name)[1].lstrip('.') in self.EXTENSIONS:
			class_name = self.lib.String.snake_to_camel(os.path.splitext(name)[0])
			path       = try_path

		# Bar /mypath/foo a
		# - - - - - - - - - - - - - - - - - - - - 
		elif not os.path.splitext(name)[1]:
			module_name = self.lib.String.camel_to_snake(name)
			for ext in self.EXTENSIONS:
				try_path = os.path.join(parent_path, f'{module_name}.{ext}')
				if os.path.isfile(try_path):
					class_name = self.lib.String.snake_to_camel(module_name)
					path       = try_path
					break

		if class_name is not None:
			route = f'{parent_route}.{class_name}'

		return path, class_name, route

	# Load the current source revision using the class's own lifecycle.
	# ----------------------------------------------------------------------
	def _load(self, source_lib, class_name, path, route):
		lib = self.lib
		key = lib.Imports.module_key(source_lib, path)

		with lib.Imports._source_lock:
			module = sys.modules.get(key)

			if module is None:
				module = lib.Imports.load_module(source_lib, path, route)
			elif os.path.getmtime(path) != module.__mtime__:
				previous = getattr(module, class_name, None)

				if isinstance(previous, type) and issubclass(previous, lib.Reloadable):
					previous._reload_source()
					module = sys.modules[key]
				else:
					module = lib.Imports.prepare_module(source_lib, path, route)

			cls = getattr(module, class_name)

			if isinstance(cls, type) and issubclass(cls, (lib.Module, lib.ModuleMeta)):
				sys.modules[key] = module

				if issubclass(cls, lib.Singleton):
					instance = cls.__dict__.get('__instance__')
					result   = cls() if instance is None else instance
				else:
					result = cls
			else:
				raise TypeError(f'Class `{path}` does not extend from `Module`')

		return result

	# Resolve the carrier without executing its Python source.
	# ----------------------------------------------------------------------
	def __call__(
		self,
		name,          # Filename or namespace name.
		parent_path,   # Physical directory of the source.
		parent_route,  # Namespace of the source.
		source_lib     # Library supplying the source.
	):
		path, class_name, route = self.__resolve__(name, parent_path, parent_route)
		file = None

		if path is not None:
			file = self.lib.File(
				source_lib, path, route,
				partial(self._load, source_lib, class_name, path, route),
				partial(os.path.getmtime, path)
			)

		return file
