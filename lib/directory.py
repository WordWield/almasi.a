# ==============================================================================
# DIRECTORY
# ==============================================================================
# Resolve filesystem namespaces and invalidate cached attributes on mutation.
# ==============================================================================

import os
import shutil
import stat
import weakref

from fnmatch import fnmatchcase

from .filesystem_item import FilesystemItem
from .file            import File
from .log             import Log
from .imports         import Imports
from .view            import View
from .module_view     import ModuleView


class Directory(FilesystemItem):

	_LIVE_EXTENSIONS = ('.stream', '.log')  # Formats exposed as live file carriers.

	# Weak references keep namespace tracking from extending object lifetimes.
	__namespace_faces__ = weakref.WeakSet()

	# Share the existing root face cache when representing that same root.
	# ----------------------------------------------------------------------
	def __init__(self, lib, path, route):
		super().__init__(lib, path, route)
		self.__children__     = lib.__children__ if self.get_path() == os.path.realpath(lib.__path__) else {}
		self.__cached_names__ = set()

		# Keep dynamic namespace names out of the class-wide shared key layout.
		# ----------------------------------------------------------------------
		self.__dict__ = dict(self.__dict__.items())
		Directory.__namespace_faces__.add(self)

	# Realize resolved children without exposing their carriers.
	# ----------------------------------------------------------------------
	def __getattr__(self, name):
		value = self.__resolve__(name)

		if value is None:
			raise AttributeError(f'Module `{self.get_route()}.{name}` does not exist or no loading method is provided')

		result = self._namespace_value(value)
		self.__dict__[name] = result
		self.__cached_names__.add(name)

		return result

	# Resolve a logical child name or exact filename without loading its content.
	# ----------------------------------------------------------------------
	def __getitem__(
		self,
		name : str  # Child name or filename including its extension.
	) -> File:
		'''Return a native File carrier by logical name or exact filename, without loading.
		Missing files raise FileNotFoundError; directories raise IsADirectoryError.
		Example: directory['main.js'] returns File, while directory.main loads content.
		'''
		path = self._destination(name)
		file = self.__resolve__(name)

		if file is not None:
			if isinstance(file, File):
				result = file
			else:
				raise IsADirectoryError(path)
		else:
			raise FileNotFoundError(path)

		return result

	# Discover effective namespace members without loading their content.
	# ----------------------------------------------------------------------
	def __iter__(self):
		yield from self._iter_members(path for _, path, _ in self._iter_layers())

	# Resolve local children before matching inherited namespace layers.
	# ----------------------------------------------------------------------
	def __resolve__(self, name):
		value = self.__children__.get(name)

		if value is None:
			value = self._resolve_child(name)

			if value is not None:
				self.__children__[name] = value

		if value is not None:
			value._namespace_lib = self._namespace_lib

		return value

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Return live file objects or the realized content of ordinary carriers.
	# ----------------------------------------------------------------------
	@staticmethod
	def _namespace_value(file):
		is_live = isinstance(file, Directory) or file.get_extension() in Directory._LIVE_EXTENSIONS
		return file if is_live else file.load()

	# Discover exact members of each layer, allowing upper layers to shadow names.
	# ----------------------------------------------------------------------
	def _iter_members(self, paths):
		visible = set()

		for path in paths:
			names = set()

			for name in sorted(os.listdir(path)):
				if not name.startswith('.'):
					value = self.__resolve__(name)

					if value is not None and value.get_path() == os.path.realpath(os.path.join(path, name)):
						stem = name if value.is_directory() else os.path.splitext(name)[0]

						if stem not in visible:
							names.add(stem)
							yield value

			visible.update(names)

	# Find a child using library and plugin precedence, without caching it.
	# ----------------------------------------------------------------------
	def _resolve_child(self, name, effective=False):
		lib     = self.get_namespace() if effective else self.get_lib()
		is_fork = lib._is_fork()
		value   = None

		for instance, path, is_root in self._iter_layers(effective):
			owner  = lib if is_fork or not is_root else instance
			source = lib if is_fork else instance
			value  = owner.__resolve__(name, path, self.get_route(), source_lib=source)

			if value is not None:
				value._namespace_lib = self.get_namespace()
				break

		return value

	# Locate the same directory in every applicable library, even if absent.
	# ----------------------------------------------------------------------
	def _iter_layers(
		self,
		effective = False,
		existing  = True
	):
		path = self.get_path()
		lib  = self.get_lib()

		for instance in lib.__instances__():
			root = os.path.realpath(instance.__path__)

			if os.path.commonpath((path, root)) == root:
				relative = os.path.relpath(path, root)
				library  = self.get_namespace() if effective else instance

				for layer in library.__instances__():
					candidate = os.path.realpath(os.path.join(layer.__path__, relative))
					if not existing or os.path.isdir(candidate):
						yield layer, candidate, relative == '.'

				break
		else:
			if not existing or os.path.isdir(path):
				yield lib, path, False

	# Accept one visible basename and refuse symbolic-link destinations.
	# ----------------------------------------------------------------------
	def _destination(self, name):
		if not isinstance(name, str) or not name or name in ('.', '..') or os.path.basename(name) != name:
			raise ValueError(f'Invalid file name: {name}')

		path = self.join(name)
		if os.path.islink(os.path.join(self.get_path(), name)):
			raise ValueError(f'Symbolic link is not allowed: {path}')

		return path

	# Select the format owner in the existing library and plugin order.
	# ----------------------------------------------------------------------
	def _plugin(self, name):
		ext    = os.path.splitext(name)[1].lstrip('.')
		plugin = None

		for instance in self.get_lib().__instances__():
			for candidate in instance.__PLUGINS__.values():
				if ext in candidate.EXTENSIONS:
					plugin = candidate
					break
			if plugin is not None:
				break

		if plugin is None:
			raise ValueError(f'Unsupported file extension: {ext}')

		return plugin

	# Invalidate a changed file in every live inherited namespace face.
	# This work runs only on mutation, never on a cached attribute lookup.
	# ----------------------------------------------------------------------
	def _invalidate_children(self, path, local=False):
		path          = os.path.abspath(path)
		parent_path   = os.path.dirname(path)
		source_lib    = self.get_lib()
		source_root   = os.path.realpath(source_lib.__path__)
		is_under_root = os.path.commonpath([source_root, parent_path]) == source_root
		relative      = os.path.relpath(parent_path, source_root) if is_under_root else None
		route         = relative.replace(os.sep, '.') if relative is not None else None
		stem          = os.path.splitext(os.path.basename(path))[0]

		if path.endswith('.py'):
			Imports.invalidate_code(path)

		for face in tuple(Directory.__namespace_faces__):
			if isinstance(face, Directory):
				is_same_directory = face.get_path() == parent_path
				is_inherited_path = (
					route is not None
					and isinstance(face.get_lib(), type(source_lib))
					and face.get_route().partition('.')[2] == ('' if route == '.' else route)
				)
				is_affected = is_same_directory or is_inherited_path
			else:
				is_affected = route == '.' and isinstance(face, type(source_lib))

			is_local = face is source_lib or (isinstance(face, Directory) and face.get_lib() is source_lib)

			if is_affected and (not local or is_local):
				for name, child in list(face.__children__.items()):
					is_same_file = child.get_path() == path
					is_same_name = name == stem or source_lib.String.camel_to_snake(name) == stem

					if is_same_file and isinstance(child, File):
						child.invalidate()

					if is_same_file or is_same_name:
						del face.__children__[name]
						face.__dict__.pop(name, None)
						face.__cached_names__.discard(name)

				for name in tuple(face.__cached_names__):
					if name == stem or source_lib.String.camel_to_snake(name) == stem:
						face.__dict__.pop(name, None)
						face.__cached_names__.discard(name)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Preserve the established public carrier-type predicate.
	# ----------------------------------------------------------------------
	def is_directory(self):
		return True

	# List matching filesystem carriers with optional descent into subdirectories.
	# ----------------------------------------------------------------------
	def list(
		self,
		mask      = '*',
		recursive = False
	):
		items = []

		for item in self:
			if fnmatchcase(item.get_name(), mask):
				items.append(item)

			if recursive and item.is_directory():
				items.extend(item.list(mask, recursive=True))

		return items

	# Join relative components without creating or requiring the result.
	# ----------------------------------------------------------------------
	def join(self, *parts):
		path = self.get_path()

		for part in parts:
			if not isinstance(part, str) or not part or os.path.isabs(part):
				raise ValueError(f'Invalid relative path: {part}')

			path = os.path.abspath(os.path.join(path, part))
			if os.path.commonpath([self.get_path(), path]) != self.get_path():
				raise ValueError(f'Path escapes directory: {part}')
			if os.path.commonpath([self.get_path(), os.path.realpath(path)]) != self.get_path():
				raise ValueError(f'Symbolic link escapes directory: {part}')

		return path

	# Create nested directories through native namespace resolution.
	# ----------------------------------------------------------------------
	def mkdir(self, *parts):
		if not parts:
			raise ValueError('Directory path is empty')

		self.join(*parts)
		names = [name for part in parts for name in part.split(os.sep)]
		if any(name in ('', '.', '..') for name in names):
			raise ValueError('Invalid directory path components')

		directory = self

		for name in names:
			path = directory.join(name)
			if os.path.islink(path):
				raise ValueError(f'Symbolic link is not allowed: {path}')

			is_existing_directory = os.path.isdir(path)
			os.makedirs(path, exist_ok=True)

			if not is_existing_directory:
				directory._invalidate_children(path)

			child = directory.__children__.get(name)
			if child is not None and child.get_path() != path:
				directory._invalidate_children(path)

			directory = directory.__resolve__(name)
			if not isinstance(directory, Directory):
				raise TypeError(f'Not a directory: {path}')

		return directory

	# Explicitly refresh cached names after an external filesystem change.
	# ----------------------------------------------------------------------
	def invalidate(self, name, local=False):
		path = self._destination(name)
		self._invalidate_children(path, local=local)

	# Import one Python module, or recursively import every visible Python file.
	# ----------------------------------------------------------------------
	def import_python(self, name=None):
		if name is None:
			result = []

			for resource in self:
				if isinstance(resource, Directory):
					result.extend(resource.import_python())
				elif isinstance(resource, File) and resource.get_name().endswith('.py'):
					module     = Imports.load_module(resource.get_lib(), resource.get_path(), resource.get_route())
					class_name = resource.get_route().rsplit('.', 1)[-1]
					candidate  = getattr(module, class_name, None)

					# Realize source-backed classes through the native Python carrier.
					# --------------------------------------------------------------
					if isinstance(candidate, type) and issubclass(candidate, self.get_lib().Module):
						resource.load()

					result.append(module)
		else:
			self._destination(name)

			if not name.endswith('.py'):
				name += '.py'

			file = self.__resolve__(name)

			if file is not None:
				if isinstance(file, File):
					route  = f'{self.get_route()}.{name[:-3]}'
					result = Imports.load_module(file.get_lib(), file.get_path(), route)
				else:
					raise TypeError(f'Not a file: {name}')
			else:
				raise FileNotFoundError(self.join(name))

		return result

	# Create a local file without truncating it and return its native carrier.
	# ----------------------------------------------------------------------
	def touch(
		self,
		name : str  # Filename including its registered extension.
	) -> File:
		path = self._destination(name)
		self._plugin(name)

		if not os.path.isfile(path):
			with open(path, 'ab'):
				os.utime(path, None)

			self._invalidate_children(path)

		file = self.__resolve__(name)

		if file is not None and file.get_path() != path:
			self._invalidate_children(path)
			file = self.__resolve__(name)

		if isinstance(file, File) and file.get_path() == path:
			result = file
		else:
			raise ValueError(f'Not a local file: {path}')

		return result

	# Serialize directly through the format owner.
	# ----------------------------------------------------------------------
	def save(
		self,
		name,       # Exact destination filename.
		value = ''  # Object accepted by the format plugin.
	):
		path   = self._destination(name)
		plugin = self._plugin(name)

		if os.path.splitext(name)[1] == '.stream':
			if isinstance(value, bytes):
				self.touch(name).write(value, append=True)
			else:
				raise TypeError('Stream file content must be bytes')
		elif os.path.splitext(name)[1] == '.log':
			self.touch(name).write(value)
		else:
			try:
				plugin.save(path, value=value)
			finally:
				self._invalidate_children(path)

	# Copy a regular file directly, without invoking a format plugin.
	# ----------------------------------------------------------------------
	def copy(self, name, source):
		path = self._destination(name)
		mode = os.stat(source).st_mode

		if not stat.S_ISREG(mode):
			raise ValueError(f'Not a regular file: {source}')
		if os.path.exists(path) and os.path.samefile(source, path):
			raise ValueError(f'Source and destination are the same file: {path}')

		try:
			with open(source, 'rb') as incoming:
				if stat.S_ISREG(os.fstat(incoming.fileno()).st_mode):
					with open(path, 'wb') as outgoing:
						shutil.copyfileobj(incoming, outgoing, 1024 * 1024)
				else:
					raise ValueError(f'Not a regular file: {source}')
		finally:
			self._invalidate_children(path)

	# Create or retarget an explicit filesystem mount.
	# ----------------------------------------------------------------------
	def link(self, name, path):
		if not isinstance(name, str) or not name or name in ('.', '..') or os.path.basename(name) != name:
			raise ValueError(f'Invalid link name: {name}')

		link_path   = os.path.join(self.get_path(), name)
		target_path = os.path.realpath(path)

		if os.path.lexists(link_path):
			if not os.path.islink(link_path):
				raise FileExistsError(f'Non-link entry already exists at `{link_path}`')

			if target_path != os.path.realpath(link_path):
				os.remove(link_path)
				os.symlink(target_path, link_path)
		else:
			os.symlink(target_path, link_path)

		self._invalidate_children(link_path)

	# Recursively load Almasi modules through their native file carriers.
	# ----------------------------------------------------------------------
	def load_modules(self):
		modules = []

		for resource in self:
			if isinstance(resource, Directory):
				modules.extend(resource.load_modules())
			elif isinstance(resource, File) and resource.get_name().endswith('.py'):
				modules.append(resource.load())

		return modules

	# Read the namespace or resolve one exact child filename.
	# ----------------------------------------------------------------------
	def load(
		self,
		name = None  # Exact filename, or None for this directory.
	):
		result = self

		if name is not None:
			self._destination(name)
			self._plugin(name)
			file = self.__resolve__(name)

			if file is not None:
				if isinstance(file, File):
					if file.get_extension() == '.stream':
						result = file.read(binary=True)
					elif isinstance(file, Log):
						result = file.read()
					else:
						result = file.load()
				else:
					raise IsADirectoryError(file.get_path())
			else:
				raise FileNotFoundError(self.join(name))

		return result

	# Read an exact physical filename without interpreting its format.
	# ----------------------------------------------------------------------
	def read(
		self,
		name   : str,          # Exact filename, including extension.
		binary : bool = False  # Return bytes instead of UTF-8 text.
	) -> str | bytes:
		path = self._destination(name)
		file = self.__resolve__(name)

		if isinstance(file, File):
			result = File.read(file, binary) if isinstance(file, Log) else file.read(binary)
		elif file is None and os.path.isfile(path):
			result = File(self.get_lib(), path, f'{self.get_route()}.{name}').read(binary)
		else:
			if file is None:
				raise FileNotFoundError(path)
			else:
				raise IsADirectoryError(path)

		return result

	# Replace local physical content without requiring a registered plugin.
	# ----------------------------------------------------------------------
	def write(
		self,
		name : str,         # Exact destination filename.
		data : str | bytes  # Physical text or bytes to store.
	) -> None:
		path = self._destination(name)

		if isinstance(data, (str, bytes)):
			binary = isinstance(data, bytes)

			try:
				with open(path, 'wb' if binary else 'w', encoding=None if binary else 'utf-8', newline=None if binary else '') as target:
					target.write(data)
			finally:
				self._invalidate_children(path)
		else:
			raise TypeError('File content must be str or bytes')

	# Observe the interpreted objects selected by their source.
	# ----------------------------------------------------------------------
	def view(
		self,
		mask,              # Basename glob or callable selecting a FilesystemItem.
		on_change = None,  # Optional callback receiving the View and its changes.
		recursive = False  # Include nested namespace members when True.
	) -> View:
		return View(self, mask, on_change, recursive)

	# Observe Python components satisfying the requested module type.
	# ----------------------------------------------------------------------
	def view_modules(
		self,
		module_type,       # Required base class or singleton type.
		on_change = None,  # Optional callback receiving the View and its changes.
		recursive = False  # Include nested namespace members when True.
	) -> ModuleView:
		return ModuleView(self, module_type, on_change, recursive)

	# List the effective namespace by relative names, including directories.
	# ----------------------------------------------------------------------
	def _view_items(
		self,
		prefix    = '',
		recursive = False
	):
		names = set()

		for _, path, _ in self._iter_layers(effective=True):
			for name in os.listdir(path):
				if not name.startswith('.'):
					names.add(name if os.path.isdir(os.path.join(path, name)) else os.path.splitext(name)[0])

		for name in sorted(names):
			item = self._resolve_child(name, effective=True)

			if item is not None:
				key = prefix + name

				yield key, item

				if recursive and item.is_directory():
					yield from item._view_items(key + '.', recursive=True)

	# Observe missing layers through their nearest existing ancestor.
	# ----------------------------------------------------------------------
	def _view_roots(self):
		roots = set()

		for _, path, _ in self._iter_layers(effective=True, existing=False):
			while not os.path.isdir(path):
				path = os.path.dirname(path)

			roots.add(path)

		return roots
