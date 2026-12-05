# ==============================================================================
# BENCHMARK THREAD
# ==============================================================================
# PURPOSE:
# Measure result-bearing Thread execution without timing thread startup.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Four execution measurements requested explicitly by CI.
# Delegates: Operation execution and discovery to Thread and Tester.
# ==============================================================================

import json

from time import perf_counter_ns

from almasi import a


class BenchmarkThread(a.Tester):

	_count = 3000  # Operations per path, keeping the focused comparison brief.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Supply the same result without coroutine scheduling.
	# ----------------------------------------------------------------------
	@staticmethod
	def _value():
		return 1

	# Supply the same result through coroutine scheduling.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _await_value():
		return 1

	# Measure result delivery to an asynchronous caller on the destination.
	# ----------------------------------------------------------------------
	@classmethod
	async def _measure_local(cls, thread, operation):
		started = perf_counter_ns()
		if hasattr(a.Future, 'aget_result'):
			for _ in range(cls._count):
				assert await thread.run(operation).aget_result() == 1
		else:
			for _ in range(cls._count):
				assert await thread.run(operation) == 1
		return (perf_counter_ns() - started) / cls._count / 1000

	# Measure result delivery to a synchronous caller on another thread.
	# ----------------------------------------------------------------------
	@classmethod
	def _measure_remote(cls, thread, operation):
		get_result = getattr(a.Future, 'get_result', None) or a.Future.result
		started = perf_counter_ns()
		for _ in range(cls._count):
			assert get_result(thread.run(operation), timeout=5) == 1
		return (perf_counter_ns() - started) / cls._count / 1000

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Compare all four paths using identical values and completion requirements.
	# ----------------------------------------------------------------------
	@classmethod
	def test_execution(
		cls
	):
		thread = a.Thread()
		thread.start()

		try:
			get_result = getattr(a.Future, 'get_result', None) or a.Future.result
			values = {}
			for name, operation in (('sync', cls._value), ('async', cls._await_value)):
				get_result(thread.run(operation), timeout=5)
				values['local ' + name]  = get_result(thread.run(cls._measure_local, thread, operation), timeout=30)
				values['remote ' + name] = cls._measure_remote(thread, operation)
		finally:
			thread.stop()

		print('THREAD_BENCHMARK ' + json.dumps(values), flush=True)
