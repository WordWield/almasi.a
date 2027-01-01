# ==============================================================================
# TEST FILESYSTEM
# ==============================================================================
# Verify native file mutations, cache coherence, and library inheritance.
# ==============================================================================

import os
import shutil
import sys
import tempfile
import types

from functools import partial
from unittest import TestCase
from unittest.mock import Mock, patch

from almasi import a


class TestFilesystem(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Construct isolated native library faces without changing real roots.
	# ----------------------------------------------------------------------
	@classmethod
	def _library(cls, name, root, ancestor):
		os.makedirs(os.path.join(root, 'root'), exist_ok=True)

		module             = types.ModuleType(name)
		module.__file__    = os.path.join(root, name + '.py')
		module.parent      = ancestor.__instance__
		sys.modules[name]  = module

		state = a.Imports.__lib__, a.Tester.__lib__, a.Undefined.__lib__
		try:
			# Execute in the owning module so extend() sees its canonical name.
			# ----------------------------------------------------------------------
			exec(f'{name} = parent.extend({name!r})', module.__dict__)
			library = module.__dict__[name]
		finally:
			a.Imports.__lib__, a.Tester.__lib__, a.Undefined.__lib__ = state

		return library

	# Fail after a writer has already produced partial content.
	# ----------------------------------------------------------------------
	@classmethod
	def _fail_write(cls, path, value):
		with open(path, 'w') as stream:
			stream.write('partial')
		raise OSError('Interrupted serialization')

	# Fail after copying some bytes into the destination.
	# ----------------------------------------------------------------------
	@classmethod
	def _fail_copy(cls, incoming, outgoing, length):
		outgoing.write(b'partial')
		raise OSError('Interrupted copy')

	# Verify that the plugin writes directly to the requested destination.
	# ----------------------------------------------------------------------
	@classmethod
	def _observe_write(cls, directory, path, value):
		assert path == directory.join('notes.md')
		with open(path, 'w') as stream:
			stream.write(value)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================


	# Install descriptors for warm and cold files only inside read scopes.
	# ----------------------------------------------------------------------
	@classmethod
	def test_scoped_file_descriptors(cls):
		with tempfile.TemporaryDirectory() as root, patch.dict(sys.modules):
			library = cls._library('descriptor_files', root, a.A)
			left    = library.mkdir('left')
			right   = library.mkdir('right')
			branch  = library.mkdir('branch', 'entry')
			tracker = a.services.Tracker

			left.save('entry.json', {'value': 1})
			right.save('entry.json', None)
			library.save('entry.json', {'root': True})
			left.save('new_entry.json', {'cold': True})

			cached = left.entry
			assert right.entry is None
			assert library.entry == {'root': True}
			assert library.branch.entry is branch
			assert 'entry' not in vars(type(left))

			with tracker.track_reads() as outer:
				assert isinstance(vars(type(left))['entry'], property)
				assert left.entry is cached
				assert right.entry is None
				assert library.entry == {'root': True}
				assert library.branch.entry is branch

				with tracker.track_reads() as inner:
					assert left.new_entry == {'cold': True}
					assert isinstance(vars(type(left))['new_entry'], property)
					assert left.new_entry == {'cold': True}
					assert left.load('entry.json') == cached

				assert 'entry' in vars(type(left))
				assert left.entry is cached

			assert {left.join('entry.json'), left.join('new_entry.json')} <= inner.observed_ids
			assert {left.join('entry.json'), right.join('entry.json'), library.join('entry.json'), left.join('new_entry.json')} <= outer.observed_ids
			assert branch.get_path() not in outer.observed_ids
			assert 'entry' not in vars(type(left))
			assert 'new_entry' not in vars(type(left))
			assert 'entry' not in vars(type(library))
			assert left.entry is cached

	# Derive carrier metadata without ordinary property aliases.
	# ----------------------------------------------------------------------
	@classmethod
	def test_identity_getters(cls):
		with tempfile.TemporaryDirectory() as root:
			file      = a.File(a, os.path.join(root, 'notes.txt'), 'almasi.notes')
			directory = a.Directory(a, root, 'almasi.files')

			for item, name, route, is_directory in (
				(file, 'notes.txt', 'almasi.notes', False),
				(directory, os.path.basename(root), 'almasi.files', True),
			):
				assert item.get_lib() is a
				assert item.get_name() == name
				assert item.get_route() == route
				assert item.get_path() == os.path.realpath(os.path.join(root, name) if item is file else root)
				assert item.is_directory() is is_directory
				assert all(not hasattr(item, alias) for alias in ('path', 'route', 'lib', 'name', 'data', 'hash', 'load_method', 'hash_method'))

			assert a.Directory.get_path is a.File.get_path
			assert a.Directory.get_route is a.File.get_route
			assert a.Directory.get_lib is a.File.get_lib
			assert a.Directory.get_name is a.File.get_name
			assert a.Directory.get_extension is a.File.get_extension
			assert directory.get_extension() == ''

			for name, extension in (('notes.txt', '.txt'), ('archive.tar.gz', '.gz'), ('README', ''), ('.gitignore', ''), ('image.PNG', '.PNG')):
				file = a.File(a, os.path.join(root, name), 'almasi.file')
				assert file.get_extension() == extension

	# Keep a legitimate null result memoized without freshness probes.
	# ----------------------------------------------------------------------
	@classmethod
	def test_explicit_null_reads(cls):
		load = Mock(return_value=None)
		hash = Mock(side_effect=AssertionError('Unexpected freshness probe'))
		file = a.File(a, __file__, 'almasi.null', load, hash)

		assert file.load() is None
		assert file.load() is None
		assert load.call_count == 2
		hash.assert_not_called()

	# Explicit reads always invoke the loader, including after a load hook.
	# ----------------------------------------------------------------------
	@classmethod
	def test_explicit_load_hook(cls):
		source = type('Source', (), {'__on_load__': Mock(side_effect=a.File.invalidate)})
		loader = Mock(return_value=source)
		file   = a.File(a, __file__, 'almasi.source', loader)

		assert file.load() is source
		source.__on_load__.assert_called_once_with(file)

		loader.return_value = 'next revision'

		assert file.load() == 'next revision'
		assert file.load() == 'next revision'
		assert loader.call_count == 3

	# Let a loaded value supply its replacement without another loader call.
	# ----------------------------------------------------------------------
	@classmethod
	def test_load_hook_replacement(cls):
		source = type('Source', (), {'__on_load__': Mock(return_value=False)})
		loader = Mock(return_value=source)
		file   = a.File(a, __file__, 'almasi.source', loader)

		assert file.load() is False
		loader.assert_called_once_with()
		source.__on_load__.assert_called_once_with(file)

	# Resolve former metadata names on both root and nested faces.
	# ----------------------------------------------------------------------
	@classmethod
	def test_namespace_names(cls):
		with tempfile.TemporaryDirectory() as root, patch.dict(sys.modules):
			library   = cls._library('filesystem_names', root, a.A)
			directory = library.mkdir('nested')

			for face in (library, directory):
				for name in ('path', 'route', 'lib', 'name', 'data', 'hash', 'load_method', 'hash_method'):
					face.save(name + '.md', name)
					assert getattr(face, name) == name
					assert face.load(name + '.md') == name

				face.save('is_directory.md', 'reserved')
				assert callable(face.is_directory) if face is directory else face.is_directory == 'reserved'
				assert face.load('is_directory.md') == 'reserved'

	# Join missing paths without creating them or resolving ordinary namespace names.
	# ----------------------------------------------------------------------
	@classmethod
	def test_join(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.files')

			assert directory.join() == os.path.realpath(root)
			assert directory.join('notes.md') == os.path.join(os.path.realpath(root), 'notes.md')
			assert directory.join('images', 'cover.png') == os.path.join(os.path.realpath(root), 'images', 'cover.png')
			assert os.listdir(root) == []

	# Reject traversal, absolute components and escaping symlinks.
	# ----------------------------------------------------------------------
	@classmethod
	def test_join_boundaries(cls):
		with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
			directory = a.Directory(a, root, 'almasi.files')
			os.symlink(outside, directory.join('escape'))

			for parts in (('/absolute',), ('..',), ('nested', '../../escape'), ('escape', 'notes.md'), (None,), ('',)):
				with TestCase().assertRaises(ValueError):
					directory.join(*parts)

	# Keep mkdir native even when a directory name coincides with a method.
	# ----------------------------------------------------------------------
	@classmethod
	def test_mkdir_and_link(cls):
		with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
			directory = a.Directory(a, root, 'almasi.files')
			child     = directory.mkdir('read', 'nested')

			assert child.is_directory()
			assert child.get_path() == directory.join('read', 'nested')
			assert directory.mkdir('read', 'nested') is child
			directory.link('mounted', outside)
			assert directory.mounted.get_path() == os.path.realpath(outside)

			with TestCase().assertRaises(ValueError):
				directory.mkdir('mounted', 'escape')
			with TestCase().assertRaises(ValueError):
				directory.link('../escape', outside)

	# Read exact formats independently of stem-based extension priority.
	# ----------------------------------------------------------------------
	@classmethod
	def test_exact_read_and_iteration(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.files')
			values    = {'notes.txt': 'text', 'notes.md': 'markdown', 'notes.json': None}

			for name, value in values.items():
				directory.save(name, value)
				assert directory.load(name) == value

			assert directory.notes is None
			assert {item.get_name(): item.load() for item in directory} == values

			plugin = a.__PLUGINS__['Json']
			directory.save('empty.json', None)
			with patch.object(plugin, 'load', wraps=plugin.load) as read:
				assert directory.load('empty.json') is None
				assert directory.load('empty.json') is None
				assert read.call_count == 2

	# Reject unsupported and missing reads without interpreting another format.
	# ----------------------------------------------------------------------
	@classmethod
	def test_read_errors(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.files')
			directory.save('missing.md.txt', 'other file')
			directory.save('snake_name.md', 'different filename')

			for name in ('../notes.md', 'notes.unsupported', '/absolute.md'):
				with TestCase().assertRaises(ValueError):
					directory.load(name)
			for name in ('missing.md', 'SnakeName.md'):
				with TestCase().assertRaises(FileNotFoundError):
					directory.load(name)

	# Reset affected retained carriers while preserving unrelated cached values.
	# ----------------------------------------------------------------------
	@classmethod
	def test_selective_cache_invalidation(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.files')
			directory.save('notes.json', {'version': 1})
			directory.save('other.json', {'stable': True})

			assert directory.notes == {'version': 1}
			stable  = directory.other
			carrier = next(item for item in directory if item.get_name() == 'notes.json')

			assert carrier.load() == {'version': 1}
			directory.save('notes.json', {'version': 2})
			assert directory.notes == {'version': 2}
			assert carrier.load() == {'version': 2}
			assert directory.other is stable
			assert directory.load('notes.json') == {'version': 2}

	# Invalidate cached content even when a direct write fails.
	# ----------------------------------------------------------------------
	@classmethod
	def test_write_failures(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.files')
			plugin    = a.__PLUGINS__['Text']

			directory.save('notes.txt', 'old')
			assert directory.notes == 'old'

			with patch.object(plugin, 'save', side_effect=cls._fail_write):
				with TestCase().assertRaises(OSError):
					directory.save('notes.txt', 'new')

			assert directory.notes == 'partial'
			assert os.listdir(root) == ['notes.txt']

	# Write directly to the final filename without a temporary file.
	# ----------------------------------------------------------------------
	@classmethod
	def test_direct_write(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.files')
			plugin    = a.__PLUGINS__['Text']

			with patch.object(plugin, 'save', side_effect=partial(cls._observe_write, directory)):
				directory.save('notes.md', 'complete')

			assert directory.notes == 'complete'
			assert os.listdir(root) == ['notes.md']

	# Preserve text and arbitrary bytes without format plugins.
	# ----------------------------------------------------------------------
	@classmethod
	def test_copy_bytes(cls):
		with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as sources:
			directory = a.Directory(a, root, 'almasi.files')

			for name, data in (('notes.txt', 'Привет'.encode()), ('sound.wav', bytes(range(256))), ('opaque.unknown', b'\x00\xff\x10')):
				source = os.path.join(sources, name)
				with open(source, 'wb') as stream:
					stream.write(data)

				for repeat in range(2):
					with patch.object(a.__PLUGINS__['Text'], 'save', side_effect=AssertionError('Plugin invoked')):
						directory.copy(name, source)
					with open(directory.join(name), 'rb') as stream:
						assert stream.read() == data

	# Reject invalid sources and same-file copies before altering the destination.
	# ----------------------------------------------------------------------
	@classmethod
	def test_copy_source_errors(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.files')
			directory.save('notes.txt', 'original')
			source = directory.join('notes.txt')

			for invalid in (source, root):
				with TestCase().assertRaises(ValueError):
					directory.copy('notes.txt', invalid)
			with TestCase().assertRaises(FileNotFoundError):
				directory.copy('notes.txt', directory.join('missing'))
			assert directory.notes == 'original'
			assert os.listdir(root) == ['notes.txt']

	# Preserve unreadable-source behavior and invalidate interrupted direct copies.
	# ----------------------------------------------------------------------
	@classmethod
	def test_copy_failures(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.files')
			directory.save('source.txt', 'new')
			directory.save('notes.txt', 'old')
			source = directory.join('source.txt')

			assert directory.notes == 'old'

			with patch('builtins.open', side_effect=PermissionError('Unreadable source')):
				with TestCase().assertRaises(PermissionError):
					directory.copy('notes.txt', source)

			assert directory.notes == 'old'

			with patch.object(shutil, 'copyfileobj', side_effect=cls._fail_copy):
				with TestCase().assertRaises(OSError):
					directory.copy('notes.txt', source)

			assert directory.notes == 'partial'
			assert sorted(os.listdir(root)) == ['notes.txt', 'source.txt']

	# Apply identical destination rules to copies and plugin writes.
	# ----------------------------------------------------------------------
	@classmethod
	def test_copy_boundaries(cls):
		with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as outside:
			directory = a.Directory(a, root, 'almasi.files')
			directory.save('source.txt', 'source')
			source = directory.join('source.txt')

			os.symlink(source, directory.join('linked.txt'))
			os.symlink(os.path.join(outside, 'missing'), directory.join('dangling'))

			for name in ('../escape', '/absolute', 'nested/file', 'linked.txt', 'dangling', '', '.', '..'):
				with TestCase().assertRaises(ValueError):
					directory.copy(name, source)

	# Reuse the root face cache for join, read, copy and writes.
	# ----------------------------------------------------------------------
	@classmethod
	def test_root_delegation(cls):
		with tempfile.TemporaryDirectory() as root, patch.dict(sys.modules):
			library = cls._library('filesystem_root', root, a.A)

			assert library.join() == os.path.realpath(library.__path__)
			library.save('source.txt', 'new')
			library.save('notes.txt', 'old')
			assert library.notes == 'old'

			library.copy('notes.txt', library.join('source.txt'))
			assert library.notes == 'new'
			assert library.load('notes.txt') == 'new'
			assert library.mkdir('images').get_path() == library.join('images')

	# Preserve local-first inheritance and refresh a newly introduced local override.
	# ----------------------------------------------------------------------
	@classmethod
	def test_inheritance(cls):
		with tempfile.TemporaryDirectory() as parent_root, tempfile.TemporaryDirectory() as child_root, patch.dict(sys.modules):
			parent = cls._library('filesystem_parent', parent_root, a.A)
			child  = cls._library('filesystem_child', child_root, type(parent))

			parent.save('root.md', 'inherited root')
			parent.mkdir('nested').save('notes.md', 'inherited')
			directory = child.mkdir('nested')

			assert all(item.get_name() != 'test.py' for item in child)
			with TestCase().assertRaises(AttributeError):
				child.test
			assert child.root == 'inherited root'
			assert directory.notes == 'inherited'
			assert directory.load('notes.md') == 'inherited'

			directory.save('notes.txt', 'local')
			assert directory.notes == 'local'
			assert parent.nested.notes == 'inherited'
			assert child.load('root.md') == 'inherited root'

			child.save('root.md', 'local root')
			assert child.root == 'local root'
			assert parent.root == 'inherited root'

	# Repeated namespace lookups use Python's own attribute cache.
	# Replacing a file clears that cache but keeps unrelated values intact.
	# ----------------------------------------------------------------------
	@classmethod
	def test_namespace_attribute_cache(cls):
		with tempfile.TemporaryDirectory() as root, patch.dict(sys.modules):
			library = cls._library('filesystem_cache', root, a.A)
			library.save('notes.json', {'version': 1})
			library.save('other.json', {'stable': True})

			first  = library.notes
			stable = library.other
			assert library.__dict__['notes'] is first

			library.save('notes.json', {'version': 2})
			assert 'notes' not in library.__dict__
			assert library.notes == {'version': 2}
			assert library.other is stable

			directory = library.mkdir('services')
			directory.save('entities.json', {'version': 1})
			assert library.services is directory
			assert directory.entities == {'version': 1}
			assert directory.__dict__['entities'] == {'version': 1}

			directory.save('entities.json', {'version': 2})
			assert 'entities' not in directory.__dict__
			assert library.services.entities == {'version': 2}

	# Explicit reads bypass cached namespace data without changing the binding.
	# ----------------------------------------------------------------------
	@classmethod
	def test_explicit_reads_bypass_namespace_cache(cls):
		with tempfile.TemporaryDirectory() as root, patch.dict(sys.modules):
			library   = cls._library('filesystem_explicit_reads', root, a.A)
			directory = library.mkdir('data')

			for face in (library, directory):
				face.save('notes.json', {'version': 1})
				first = face.notes
				file  = face.__children__['notes']

				with open(file.get_path(), 'w') as stream:
					stream.write('{"version": 2}')

				assert file.load() == {'version': 2}
				assert face.load('notes.json') == {'version': 2}
				assert face.notes is first
				assert face.__children__['notes'] is file

	# Verify carriers represent data independently of Resource observation.
	# ----------------------------------------------------------------------
	@classmethod
	def test_filesystem_item_identity(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.item_identity')
			directory.save('notes.json', 1)
			file = directory.list()[0]

			for item in (directory, file):
				assert isinstance(item, a.FilesystemItem)
				assert isinstance(item, a.Module)
				assert not isinstance(item, a.Resource)

	# Verify explicit subscriptions preserve namespace caching.
	# ----------------------------------------------------------------------
	@classmethod
	def test_filesystem_item_subscription(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.item_subscription')
			nested    = directory.mkdir('nested')
			nested.save('notes.json', 1)
			file     = nested.list()[0]
			cached = nested.notes

			resource = file.get_resource()
			assert isinstance(resource, a.Resource)
			assert resource.observed_ids == {file.get_path()}
			assert resource.callback is None

			resource = directory.get_resource()
			assert isinstance(resource, a.Resource)
			assert resource.observed_ids == {
				directory.get_path(), nested.get_path(), file.get_path()
			}
			assert resource.callback is None
			assert nested.__dict__['notes'] is cached

	# Core activates its manager without starting a filesystem observation thread.
	# ----------------------------------------------------------------------
	@classmethod
	def test_file_manager_activation(cls):
		assert any(manager.__name__ == 'FileManager' for manager in a.DataManager.__subclasses__())
		manager = a.services.FileManager
		a.start()
		assert a.services.FileManager is manager

		with patch.object(a.DataManager, 'get_thread', wraps=a.DataManager.get_thread) as get_thread:
			resource = a.Resource({42})
			a.tests.TestResourceSubscriptions._observe(resource, Mock())

			try:
				get_thread.assert_called_once_with()
			finally:
				a.tests.TestResourceSubscriptions._release(resource)

	# Use the same serving destination from the base and its source adapter.
	# ----------------------------------------------------------------------
	@classmethod
	def test_shared_observation_thread(cls):
		worker_thread = a.DataManager.get_thread()

		assert a.services.FileManager.get_thread() is worker_thread
		assert a.DataManager.get_thread() is worker_thread
		assert worker_thread.run(a.Thread.get_current).get_result(timeout=5) is worker_thread

	# Deliver initial filesystem membership only to each new subscriber.
	# ----------------------------------------------------------------------
	@classmethod
	def test_initial_filesystem_membership(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.initial_membership')
			nested    = directory.mkdir('nested')
			empty     = directory.mkdir('empty')
			nested.save('notes.json', 1)
			file      = nested.list()[0]
			manager   = a.services.FileManager
			first     = Mock()
			second    = Mock()
			mixed     = Mock()
			only_o    = Mock()
			resources = []

			with patch.object(manager, 'get_thread', return_value=Mock()):
				try:
					resources.append(a.tests.TestResourceSubscriptions._observe(directory, first))
					resources.append(a.tests.TestResourceSubscriptions._observe(directory, second))
					expected = dict.fromkeys(
						(directory.get_path(), nested.get_path(), empty.get_path(), file.get_path()),
						a.DataManager.ADDED
					)
					first.assert_called_once_with(expected)
					second.assert_called_once_with(expected)

					resource = a.Resource({file.get_path(), 42})
					resources.append(resource)
					a.tests.TestResourceSubscriptions._observe(resource, mixed)
					mixed.assert_called_once_with({file.get_path(): a.DataManager.ADDED})
					assert resource.observed_ids == {file.get_path(), 42}

					resource = a.Resource({42})
					resources.append(resource)
					a.tests.TestResourceSubscriptions._observe(resource, only_o)
					only_o.assert_not_called()
					first.assert_called_once_with(expected)
					second.assert_called_once_with(expected)
				finally:
					for resource in resources:
						a.tests.TestResourceSubscriptions._release(resource)

	# Verify recursive listing applies the mask without pruning subdirectories.
	# ----------------------------------------------------------------------
	@classmethod
	def test_recursive_directory_list(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.recursive_list')
			nested    = directory.mkdir('nested')

			directory.save('first.json', 1)
			nested.save('second.json', 2)
			nested.mkdir('deep').save('third.txt', 'three')

			assert {item.get_name() for item in directory.list()} == {'first.json', 'nested'}
			assert {item.get_name() for item in directory.list(recursive=True)} == {
				'first.json', 'nested', 'second.json', 'deep', 'third.txt'
			}
			assert {item.get_name() for item in directory.list('*.json', recursive=True)} == {
				'first.json', 'second.json'
			}
			assert {item.get_name() for item in directory.list('*.txt', recursive=True)} == {'third.txt'}

	# Enumerate inherited files once, with native precedence at every depth.
	# ----------------------------------------------------------------------
	@classmethod
	def test_effective_directory_list(cls):
		with tempfile.TemporaryDirectory() as parent_root, tempfile.TemporaryDirectory() as child_root:
			try:
				parent = cls._library('listing_parent', parent_root, a.A)
				child  = cls._library('listing_child', child_root, type(parent))

				base      = parent.mkdir('components')
				effective = child.mkdir('components')

				base.save('inherited.json', 1)
				base.save('override.json', 2)
				base.mkdir('nested').save('base.txt', 'base')
				base.mkdir('parent_only').save('deep.txt', 'deep')

				effective.save('override.json', 3)
				effective.save('local.json', 4)
				effective.mkdir('nested').save('local.txt', 'local')
				effective.save('.hidden.txt', 'hidden')

				files = {item.get_name(): item for item in effective.list('*.json')}

				assert set(files) == {'inherited.json', 'override.json', 'local.json'}
				assert files['inherited.json'].get_lib() is parent
				assert files['inherited.json'].get_path() == base.join('inherited.json')
				assert files['override.json'].get_lib() is child
				assert files['override.json'].get_path() == effective.join('override.json')
				assert {name: item.load() for name, item in files.items()} == {
					'inherited.json': 1, 'override.json': 3, 'local.json': 4
				}
				assert effective.inherited == 1
				assert effective.override == 3

				text_files = {item.get_name(): item.get_path() for item in effective.list('*.txt', recursive=True)}

				assert text_files == {
					'base.txt': base.join('nested', 'base.txt'),
					'local.txt': effective.join('nested', 'local.txt'),
					'deep.txt': base.join('parent_only', 'deep.txt')
				}
				assert {item.get_name() for item in base.list('*.json')} == {'inherited.json', 'override.json'}

				# Initial subscription discovery uses the same effective file set.
				# --------------------------------------------------------------
				events   = []
				resource = a.tests.TestResourceSubscriptions._observe(effective, events.append)

				try:
					expected = {effective.get_path()} | {item.get_path() for item in effective.list(recursive=True)}
					assert resource.observed_ids == expected
					assert events[0] == dict.fromkeys(expected, a.DataManager.ADDED)
					assert base.join('override.json') not in expected
				finally:
					a.tests.TestResourceSubscriptions._release(resource)
			finally:
				sys.modules.pop('listing_child', None)
				sys.modules.pop('listing_parent', None)

	# Let a local member hide an inherited member regardless of its carrier type.
	# ----------------------------------------------------------------------
	@classmethod
	def test_effective_directory_type_overrides(cls):
		with tempfile.TemporaryDirectory() as parent_root, tempfile.TemporaryDirectory() as child_root:
			try:
				parent = cls._library('override_parent', parent_root, a.A)
				child  = cls._library('override_child', child_root, type(parent))

				base      = parent.mkdir('components')
				effective = child.mkdir('components')

				base.mkdir('settings').save('hidden.txt', 'parent')
				base.save('options.json', 1)
				base.save('format.txt', 'parent')
				base.save('inherited.txt', 'visible')

				effective.save('settings.json', 2)
				effective.mkdir('options').save('visible.txt', 'child')
				effective.save('format.json', 3)
				effective.save('format.md', 'same layer')

				assert effective.settings == 2
				assert effective.options.is_directory()

				assert sorted(item.get_name() for item in effective) == [
					'format.json', 'format.md', 'inherited.txt', 'options', 'settings.json'
				]
				assert [item.get_path() for item in effective.list('settings.json')] == [
					effective.join('settings.json')
				]
				assert {item.get_path() for item in effective.list('*.txt', recursive=True)} == {
					base.join('inherited.txt'), effective.join('options', 'visible.txt')
				}
				assert {item.get_name() for item in base.list()} == {
					'settings', 'options.json', 'format.txt', 'inherited.txt'
				}
			finally:
				sys.modules.pop('override_child', None)
				sys.modules.pop('override_parent', None)

	# Keep the layer-specific test runner independent of inherited discovery.
	# ----------------------------------------------------------------------
	@classmethod
	def test_effective_listing_preserves_test_layers(cls):
		with tempfile.TemporaryDirectory() as parent_root, tempfile.TemporaryDirectory() as child_root, patch.dict(sys.modules):
			parent = cls._library('test_layer_parent', parent_root, a.A)
			child  = cls._library('test_layer_child', child_root, type(parent))

			for library, name in ((parent, 'parent'), (child, 'child')):
				directory = library.mkdir('tests')
				filename  = f'test_{name}.py'
				class_name = a.String.snake_to_camel(filename.removesuffix('.py'))

				with open(directory.join(filename), 'w', encoding='utf-8') as source:
					source.write(f'''
from almasi import a


class {class_name}(a.Tester):

	@classmethod
	def test_one(cls):
		assert True
''')

			assert a.Tester.run_layer(parent) == (1, 1)
			assert a.Tester.run_layer(child) == (1, 1)

	# A parent mutation must also refresh a child's previously resolved path.
	# ----------------------------------------------------------------------
	@classmethod
	def test_inherited_namespace_cache_invalidation(cls):
		with tempfile.TemporaryDirectory() as parent_root, tempfile.TemporaryDirectory() as child_root, patch.dict(sys.modules):
			parent = cls._library('cache_parent', parent_root, a.A)
			child  = cls._library('cache_child', child_root, type(parent))

			parent.save('notes.json', {'value': 1})
			parent.mkdir('services').save('entities.json', {'value': 1})

			assert child.notes == {'value': 1}
			assert child.services.entities == {'value': 1}

			parent.save('notes.json', {'value': 2})
			parent.services.save('entities.json', {'value': 2})

			assert child.notes == {'value': 2}
			assert child.services.entities == {'value': 2}

			# Creating a local directory replaces an already cached inherited one.
			child.mkdir('services').save('entities.json', {'local': True})
			assert child.services.entities == {'local': True}
			assert parent.services.entities == {'value': 2}

	# Changing a symlink mount invalidates the previously cached directory face.
	# ----------------------------------------------------------------------
	@classmethod
	def test_link_invalidates_namespace_cache(cls):
		with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
			directory = a.Directory(a, root, 'almasi.mounts')

			directory.link('mounted', first)
			first_face = directory.mounted
			assert first_face.get_path() == os.path.realpath(first)

			directory.link('mounted', second)
			assert directory.mounted.get_path() == os.path.realpath(second)
			assert directory.mounted is not first_face

	# Invalidate retained JSON carriers after byte copying without serialization.
	# ----------------------------------------------------------------------
	@classmethod
	def test_copy_refreshes_carriers(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.files')
			directory.save('notes.json', None)
			directory.save('source.json', {'copied': True})
			carrier = next(item for item in directory if item.get_name() == 'notes.json')

			assert carrier.load() is None
			assert directory.notes is None
			directory.copy('notes.json', directory.join('source.json'))

			assert carrier.load() == {'copied': True}
			assert directory.notes == {'copied': True}
			assert directory.load('notes.json') == {'copied': True}

	# Recognize same-file aliases before writing the destination.
	# ----------------------------------------------------------------------
	@classmethod
	def test_copy_source_aliases(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.files')
			directory.save('notes.txt', 'original')
			source = directory.join('notes.txt')

			os.link(source, directory.join('hard.txt'))
			os.symlink(source, directory.join('symbolic.txt'))

			for name in ('hard.txt', 'symbolic.txt'):
				with TestCase().assertRaises(ValueError):
					directory.copy('notes.txt', directory.join(name))
			assert directory.notes == 'original'
			assert sorted(os.listdir(root)) == ['hard.txt', 'notes.txt', 'symbolic.txt']

	# Propagate format and read failures without memoizing an unsuccessful load.
	# ----------------------------------------------------------------------
	@classmethod
	def test_read_failure_recovery(cls):
		with tempfile.TemporaryDirectory() as root:
			directory = a.Directory(a, root, 'almasi.files')
			directory.save('notes.json', {'ready': True})

			with patch('builtins.open', side_effect=PermissionError('Unreadable file')):
				with TestCase().assertRaises(PermissionError):
					directory.load('notes.json')
			assert directory.load('notes.json') == {'ready': True}

			with open(directory.join('invalid.json'), 'w') as stream:
				stream.write('{')
			with TestCase().assertRaises(ValueError):
				directory.load('invalid.json')
			directory.save('invalid.json', None)
			assert directory.load('invalid.json') is None

	# Create ordinary and live files through the same native directory contract.
	# ----------------------------------------------------------------------
	@classmethod
	def test_touch(cls):
		with tempfile.TemporaryDirectory() as root, patch.dict(sys.modules):
			library   = cls._library('touch_files', root, a.A)
			directory = library.mkdir('nested')
			library.touch('settings.json').save({'ready': True})
			assert library.settings == {'ready': True}

			directory.touch('notes.txt').write('first')
			assert directory.notes == 'first'
			assert directory.touch('notes.txt').read() == 'first'
			directory.touch('notes.txt').append('é')
			assert directory.notes == 'firsté'
			assert directory.touch('notes.txt').read(position=5, length=1) == 'é'

			library.touch('data.stream').write(b'abc', binary=True)
			assert library.data.read(binary=True) == b'abc'
			directory.touch('output.log').write('ready')
			assert directory.output.read()[0][1] == 'ready'
