# ==============================================================================
# ROLLBACK
# ==============================================================================
# PURPOSE:
# Restore controlled instance state if an admitted native function fails.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Admission, before-images and restoration of isolated state.
# Delegates: Symbolic instruction dependencies to Compiler.
# ==============================================================================

import dis
import inspect
import types
from functools import wraps

from almasi import a


class Rollback(a.base.Decorator):

	_OPS = frozenset((
		'RESUME', 'NOP', 'EXTENDED_ARG', 'LOAD_FAST', 'LOAD_CONST', 'STORE_ATTR',
		'RETURN_VALUE', 'LOAD_GLOBAL', 'PUSH_NULL', 'PRECALL', 'CALL', 'POP_TOP',
		'LOAD_METHOD', 'POP_JUMP_FORWARD_IF_FALSE', 'POP_JUMP_FORWARD_IF_TRUE',
		'JUMP_FORWARD', 'RAISE_VARARGS'
	))  # Native instructions whose effects can be checked before execution.

	_VALUES     = (type(None), bool, int, float, str, bytes, object)  # Values without custom lifetime effects.
	_BOUNDARIES = inspect.CO_GENERATOR | inspect.CO_COROUTINE | inspect.CO_ASYNC_GENERATOR  # Deferred execution.
	_VARIADIC   = inspect.CO_VARARGS | inspect.CO_VARKEYWORDS  # Calls requiring full signature binding.
	_MISSING    = object()  # Distinguish an absent class declaration from an ordinary value.
	_PROTOCOL   = ('__getattribute__', '__setattr__', '__delattr__')  # Native instance storage operations.
	_DESCRIPTORS = ('__get__', '__set__', '__delete__')  # Attribute operations that may execute code.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Admit only the bare native-function decorator form.
	# ----------------------------------------------------------------------
	def __new__(
		cls,
		method = None  # Python function to protect.
	):
		if type(method) is types.FunctionType:
			result = super().__new__(cls, method)
		else:
			raise a.exceptions.RollbackImpossible('Expected a native Python function')

		return result

	# Prepare static admission once and preserve native function binding.
	# ----------------------------------------------------------------------
	def __call__(
		self,
		method  # Original native function whose state changes are protected.
	):
		code        = self._get_native_code(method)
		paths       = self._get_certificate(code)

		@wraps(method)
		def execute(*args, **kwargs):
			return self._execute(method, code, paths, args, kwargs)

		return execute

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Read native class declarations without invoking a metaclass attribute override.
	# ----------------------------------------------------------------------
	@staticmethod
	def _get_slots(cls):
		bases = type.__dict__['__mro__'].__get__(cls)
		return tuple(type.__dict__['__dict__'].__get__(base) for base in bases)

	# Find the declaration that owns a native attribute or protocol.
	# ----------------------------------------------------------------------
	@classmethod
	def _get_slot(cls, slots, name):
		result = cls._MISSING

		for slot in slots:
			if name in slot:
				result = slot[name]
				break

		return result

	# Admit only values whose storage or release cannot invoke a custom lifetime protocol.
	# ----------------------------------------------------------------------
	@classmethod
	def _check_value(cls, value, seen):
		kind = type(value)

		if kind is dict:
			if id(value) not in seen:
				seen.add(id(value))

				for key, item in value.items():
					if type(key) is str:
						cls._check_value(item, seen)
					else:
						raise a.exceptions.RollbackImpossible('Non-native dictionary key')
		elif not any(kind is allowed for allowed in cls._VALUES):
			raise a.exceptions.RollbackImpossible('Unproved value lifetime')

	# Obtain native storage and validate every requested attribute against its actual declaration.
	# ----------------------------------------------------------------------
	@classmethod
	def _get_storage(
		cls,
		receiver,
		name,
		storages = None
	):
		identity = id(receiver)
		entry    = None if storages is None else storages.get(identity)

		if entry is None:
			slots = cls._get_slots(type(receiver))

			if all(cls._get_slot(slots, item) is vars(object)[item] for item in cls._PROTOCOL):
				if type(cls._get_slot(slots, '__dict__')) is types.GetSetDescriptorType:
					storage = object.__getattribute__(receiver, '__dict__')

					if type(storage) is dict and all(type(key) is str for key in storage):
						entry = (receiver, storage, slots)

						if storages is not None:
							storages[identity] = entry
					else:
						raise a.exceptions.RollbackImpossible('Unproved attribute mapping')
				else:
					raise a.exceptions.RollbackImpossible('Unproved instance storage')
			else:
				raise a.exceptions.RollbackImpossible('Custom attribute protocol')

		_, storage, slots = entry

		if name is not None:
			declaration = cls._get_slot(slots, name)

			if declaration is not cls._MISSING:
				protocol = cls._get_slots(type(declaration))

				if any(cls._get_slot(protocol, item) is not cls._MISSING for item in cls._DESCRIPTORS):
					raise a.exceptions.RollbackImpossible('Custom attribute descriptor')

		return storage

	# Validate function identity and metadata before inspecting its calling convention.
	# ----------------------------------------------------------------------
	@staticmethod
	def _get_native_code(function):
		if type(function) is types.FunctionType:
			metadata = function.__dict__
			if all(type(key) is str for key in metadata) and not (
				'__signature__' in metadata or '__text_signature__' in metadata
			):
				defaults = function.__defaults__
				named    = function.__kwdefaults__
				annotations = function.__annotations__

				if (defaults is None or type(defaults) is tuple) and (
					named is None or type(named) is dict and all(type(key) is str for key in named)
				) and type(annotations) is dict and all(type(key) is str for key in annotations):
					result = function.__code__
				else:
					raise a.exceptions.RollbackImpossible('Unproved callable metadata')
			else:
				raise a.exceptions.RollbackImpossible('Custom callable signature')
		else:
			raise a.exceptions.RollbackImpossible('Unproved callable')

		return result

	# Establish static reversibility facts before preparing a native invocation.
	# ----------------------------------------------------------------------
	@classmethod
	def _get_certificate(cls, code):
		if not (code.co_exceptiontable or code.co_freevars or code.co_cellvars or code.co_flags & cls._BOUNDARIES):
			for value in code.co_consts:
				cls._check_value(value, set())

			instructions = list(dis.get_instructions(code, adaptive=False))
			unknown      = {item.opname for item in instructions} - cls._OPS

			if not unknown:
				try:
					paths, _ = a.Compiler.get_dependencies(code)
				except (AssertionError, ValueError, IndexError, KeyError) as error:
					raise a.exceptions.RollbackImpossible('Dependency projection refused') from error

				for path in paths:
					for effect in path[2][1:]:
						kind = effect[0]
						if kind.startswith('store-attribute:'):
							if kind.split(':', 1)[1].startswith('__'):
								raise a.exceptions.RollbackImpossible('Special attribute')
						elif kind not in ('call', 'truth') and not kind.startswith(('global:', 'attribute:')):
							raise a.exceptions.RollbackImpossible('Unproved effect')

				result = paths
			else:
				raise a.exceptions.RollbackImpossible('Unproved instructions: ' + ', '.join(sorted(unknown)))
		else:
			raise a.exceptions.RollbackImpossible('Unproved native execution boundary')

		return result

	# Resolve a compiler operand to its actual stable native binding without calling its producer.
	# ----------------------------------------------------------------------
	@classmethod
	def _resolve(cls, function, arguments, term, journal):
		kind = term[0]

		if len(term) == 1 and type(kind) is str and kind.startswith('input:'):
			name   = function.__code__.co_varnames[int(kind.split(':', 1)[1])]
			result = arguments[name]
		elif len(term) == 1 and type(kind) is str and kind.startswith('global:'):
			name      = kind.split(':', 1)[1]
			namespace = function.__globals__

			if all(type(key) is str for key in namespace) and name in namespace:
				result = namespace[name]
			else:
				raise a.exceptions.RollbackImpossible('Unproved global binding')
		elif len(term) == 2 and type(kind) is str and kind.startswith('attribute:'):
			name        = kind.split(':', 1)[1]
			receiver    = cls._resolve(function, arguments, term[1], journal)
			storage     = cls._get_storage(receiver, None)
			declaration = cls._get_slot(cls._get_slots(type(receiver)), name)

			if (id(storage), name) not in journal and name not in storage and type(declaration) is types.FunctionType:
				result = types.MethodType(declaration, receiver)
			else:
				raise a.exceptions.RollbackImpossible('Unproved method binding')
		elif len(term) == 1 and type(kind) is tuple and kind[0] == 'constant':
			result = None if kind[1] is None else function.__code__.co_consts[kind[1]]
		else:
			raise a.exceptions.RollbackImpossible('Unproved dependency')

		return result

	# Select a branch only through an actual native Boolean input.
	# ----------------------------------------------------------------------
	@classmethod
	def _get_guard(cls, function, arguments, term, journal):
		if len(term) == 1 and type(term[0]) is str and term[0].startswith('input:'):
			value = cls._resolve(function, arguments, term, journal)

			if type(value) is bool:
				result = value
			else:
				raise a.exceptions.RollbackImpossible('Unproved truth protocol')
		else:
			raise a.exceptions.RollbackImpossible('Unproved guard dependency')

		return result

	# Record each actual storage cell once, before any native body effect.
	# ----------------------------------------------------------------------
	@classmethod
	def _save(cls, function, arguments, effect, journal, storages):
		name     = effect[0].split(':', 1)[1]
		receiver = cls._resolve(function, arguments, effect[1], journal)
		value    = cls._resolve(function, arguments, effect[2], journal)
		storage  = cls._get_storage(receiver, name, storages)
		key      = (id(storage), name)

		cls._check_value(value, set())

		if key not in journal:
			previous = storage.get(name)
			cls._check_value(previous, set())
			journal[key] = storage, name, name in storage, previous

	# Expand the selected invocation and its native callees into one restoration journal.
	# ----------------------------------------------------------------------
	@classmethod
	def _get_plan(
		cls,
		function,
		args,
		kwargs,
		journal,
		active,
		paths = None,
		code  = None
	):
		if type(function) is types.MethodType:
			args     = (function.__self__, *args)
			function = function.__func__

		code     = cls._get_native_code(function) if code is None else code
		identity = id(code)

		if identity not in active:
			paths = cls._get_certificate(code) if paths is None else paths

			is_positional = (
				not kwargs and len(args) == code.co_argcount and not code.co_kwonlyargcount
				and not code.co_flags & cls._VARIADIC
			)

			if is_positional:
				arguments = dict(zip(code.co_varnames, args))
			else:
				binding = inspect.signature(function, follow_wrapped=False).bind(*args, **kwargs)
				binding.apply_defaults()
				arguments = binding.arguments

			selected = [path for path in paths if all(
				cls._get_guard(function, arguments, guard[1], journal) is (guard[0] == 'true')
				for guard in path[1][1:]
			)]

			if len(selected) == 1:
				path     = selected[0]
				storages = {}

				active.add(identity)

				try:
					for effect in path[2][1:]:
						kind = effect[0]

						if kind.startswith('store-attribute:'):
							cls._save(function, arguments, effect, journal, storages)
						elif kind == 'call':
							callee = cls._resolve(function, arguments, effect[1], journal)
							values = tuple(cls._resolve(function, arguments, term, journal) for term in effect[2:])
							cls._get_plan(callee, values, {}, journal, active)
						elif kind == 'truth':
							cls._get_guard(function, arguments, effect[1], journal)
						else:
							cls._resolve(function, arguments, effect, journal)

					if path[3][0] == 'raise':
						error = cls._resolve(function, arguments, path[3][1], journal)

						if not issubclass(type(error), BaseException):
							raise a.exceptions.RollbackImpossible('Unproved exception instance')
				finally:
					active.remove(identity)
			else:
				raise a.exceptions.RollbackImpossible('Unproved unique control path')
		else:
			raise a.exceptions.RollbackImpossible('Cyclic call dependency')

	# Run only after admission; restore prepared before-images on exceptional completion.
	# ----------------------------------------------------------------------
	@classmethod
	def _execute(cls, function, code, paths, args, kwargs):
		if cls._get_native_code(function) is code:
			journal = {}

			try:
				cls._get_plan(function, args, kwargs, journal, set(), paths, code)
			except RecursionError as error:
				raise a.exceptions.RollbackImpossible('Dependency budget exceeded') from error

			try:
				result = function(*args, **kwargs)
			except BaseException:
				for storage, name, present, previous in reversed(tuple(journal.values())):
					if present:
						storage[name] = previous
					else:
						storage.pop(name, None)

				raise
		else:
			raise a.exceptions.RollbackImpossible('Changed callable implementation')

		return result
