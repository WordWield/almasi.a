# ==============================================================================
# TEST ROLLBACK
# ==============================================================================
# PURPOSE:
# Verify native admission, restoration and per-invocation overhead.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Compiler and decorator integration tests.
# Delegates: Execution and discovery to the native Tester.
# ==============================================================================

import cProfile
import dis
import pstats
import statistics
import sys
import timeit
from functools import partial

from almasi import a


class TestRollback(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Provide a single native attribute write as a baseline.
	# ----------------------------------------------------------------------
	@staticmethod
	def _store(receiver, value):
		receiver.value = value

	# Exercise native fallback binding when a default or keyword is supplied.
	# ----------------------------------------------------------------------
	@staticmethod
	def _store_default(receiver, value=3):
		receiver.value = value

	# Expose the original exception after a native write.
	# ----------------------------------------------------------------------
	@staticmethod
	def _fail(receiver, value, error):
		receiver.value = value
		raise error

	# Compose actual native Core methods and select a Boolean branch.
	# ----------------------------------------------------------------------
	@staticmethod
	def _region(container, file, blocked, values):
		container.__init__('new', 'image')
		if blocked:
			values.append('unadmitted')
		else:
			file.invalidate()

	# Invoke native methods and propagate an input exception after both writes.
	# ----------------------------------------------------------------------
	@staticmethod
	def _nested_failure(container, file, error):
		container.__init__('new', 'image')
		file.invalidate()
		raise error

	# Capture an expected failure without retaining its traceback between repetitions.
	# ----------------------------------------------------------------------
	@staticmethod
	def _catch_failure(function, receiver, error):
		try:
			function(receiver, 7, error)
		except RuntimeError as actual:
			assert actual is error
			error.__traceback__ = None
		else:
			raise AssertionError('Expected original exception')

	# Measure native calls in microseconds using several independent timings.
	# ----------------------------------------------------------------------
	@staticmethod
	def _measure(function):
		number = 2000
		return statistics.median(timeit.repeat(function, number=number, repeat=5)) * 1e6 / number

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Verify exact compiler operands and refusal on unsupported interpreter versions.
	# ----------------------------------------------------------------------
	@classmethod
	def test_compiler(cls):
		code = cls._store.__code__

		if sys.version_info[:2] == (3, 11):
			paths, roots = a.Compiler.get_dependencies(code)
			assert paths[0][2][1] == ('store-attribute:value', ('input:0',), ('input:1',))
			index = next(item.arg for item in dis.get_instructions(code) if item.opname == 'LOAD_CONST')
			assert paths[0][3] == ('return', (('constant', index),))
			assert roots

			offsets = {item.offset for item in dis.get_instructions(code)}
			assert a.Compiler.get_dependencies(code, offsets) == (paths, roots)

			try:
				a.Compiler.get_dependencies(code, {min(offsets), max(offsets)})
			except AssertionError:
				assert True
			else:
				raise AssertionError('Disconnected instructions admitted')
		else:
			try:
				a.Compiler.get_dependencies(code)
			except ValueError:
				assert True
			else:
				raise AssertionError('Unsupported interpreter admitted')

	# Verify native method binding, successful commit and exact exceptional restoration.
	# ----------------------------------------------------------------------
	@classmethod
	def test_restore(cls):
		if sys.version_info[:2] == (3, 11):
			Receiver = type('Receiver', (), {'update': a.rollback(cls._store)})
			receiver = Receiver()
			execute  = a.rollback(cls._fail)
			error    = RuntimeError('original')

			assert receiver.update(3) is None
			assert receiver.value == 3

			for present in (False, True):
				previous = object()
				if present:
					receiver.value = previous
				else:
					vars(receiver).pop('value', None)

				try:
					execute(receiver, 7, error)
				except RuntimeError as actual:
					assert actual is error
				else:
					raise AssertionError('Expected failure')

				assert ('value' in vars(receiver)) is present
				assert not present or receiver.value is previous
		else:
			try:
				a.rollback(cls._store)
			except a.exceptions.RollbackImpossible:
				assert True
			else:
				raise AssertionError('Unsupported interpreter admitted')

	# Verify real Core dispatch, path selection and refusal before an earlier reversible write.
	# ----------------------------------------------------------------------
	@classmethod
	def test_composition(cls):
		if sys.version_info[:2] == (3, 11):
			container = a.Container('old', 'old')
			file      = a.File(a, __file__, 'rollback.test')
			values    = []
			execute   = a.rollback(cls._region)
			fail      = a.rollback(cls._nested_failure)
			before    = (vars(container).copy(), vars(file).copy())
			error     = RuntimeError('original')

			try:
				fail(container, file, error)
			except RuntimeError as actual:
				assert actual is error
			else:
				raise AssertionError('Expected failure')

			for receiver, previous in zip((container, file), before):
				assert vars(receiver).keys() == previous.keys()
				assert all(vars(receiver)[key] is value for key, value in previous.items())

			try:
				execute(container, file, True, values)
			except a.exceptions.RollbackImpossible:
				assert container.name == 'old'
				assert not values
			else:
				raise AssertionError('Opaque call admitted')

			assert execute(container, file, False, values) is None
			assert container.name == 'new'

	# Recheck dynamic storage and current argument binding on every invocation.
	# ----------------------------------------------------------------------
	@classmethod
	def test_revalidate(cls):
		if sys.version_info[:2] == (3, 11):
			Receiver = type('Receiver', (), {})
			receiver = Receiver()
			function = cls._store_default
			execute  = a.rollback(function)
			defaults = function.__defaults__

			try:
				execute(receiver)
				assert receiver.value == 3
				function.__defaults__ = (8,)
				execute(receiver)
				assert receiver.value == 8
				execute(receiver, value=9)
				assert receiver.value == 9
				execute(receiver, 10)
				assert receiver.value == 10

				Receiver.value = property(lambda self: 11)

				try:
					execute(receiver, 12)
				except a.exceptions.RollbackImpossible:
					assert vars(receiver)['value'] == 10
				else:
					raise AssertionError('Changed attribute declaration admitted')
			finally:
				function.__defaults__ = defaults

	# Reject invalid callable types before executing them.
	# ----------------------------------------------------------------------
	@classmethod
	def test_refusal(cls):
		for function in (list.append, object()):
			try:
				a.rollback(function)
			except a.exceptions.RollbackImpossible:
				assert True
			else:
				raise AssertionError('Unsupported callable admitted')

	# Report measured costs without imposing an arbitrary performance threshold.
	# ----------------------------------------------------------------------
	@classmethod
	def test_performance(cls):
		if sys.version_info[:2] == (3, 11):
			receiver  = type('Receiver', (), {})()
			container = a.Container('old', 'old')
			error     = RuntimeError('original')
			cases     = (
				('one-write', cls._store, (receiver, 7)),
				('four-writes', a.Container.__init__, (container, 'new', 'image')),
			)

			for name, function, args in cases:
				decorated = a.rollback(function)
				native    = cls._measure(partial(function, *args))
				protected = cls._measure(partial(decorated, *args))
				print(f'ROLLBACK_BENCH {name}: native={native:.3f} us protected={protected:.3f} us '
					f'overhead={protected - native:.3f} us ratio={protected / native:.2f}x', flush=True)

				profile = cProfile.Profile()
				profile.enable()
				for _ in range(1000):
					decorated(*args)
				profile.disable()
				print(f'ROLLBACK_PROFILE {name}', flush=True)
				pstats.Stats(profile).sort_stats('cumulative').print_stats(12)

			decorated = a.rollback(cls._fail)
			native    = cls._measure(partial(cls._catch_failure, cls._fail, receiver, error))
			protected = cls._measure(partial(cls._catch_failure, decorated, receiver, error))
			print(f'ROLLBACK_BENCH failure: native={native:.3f} us protected={protected:.3f} us '
				f'overhead={protected - native:.3f} us ratio={protected / native:.2f}x', flush=True)
