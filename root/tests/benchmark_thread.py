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

import asyncio
import json

from concurrent.futures import ThreadPoolExecutor
from threading          import Barrier
from time               import perf_counter_ns

from almasi import a


class BenchmarkThread(a.Tester):

	_count     = 10000  # Operations per path to reduce scheduler measurement noise.
	_producers = 4     # Independent synchronous callers competing for one destination.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Measure ready and suspended group observation without producer setup.
	# ----------------------------------------------------------------------
	@classmethod
	async def _measure_groups(cls, wait, ready):
		started = perf_counter_ns()
		for _ in range(cls._count):
			future = a.Future()
			if ready:
				future.set_result(1)
			else:
				asyncio.get_running_loop().call_soon(future.set_result, 1)

			assert await wait(future) == ({future}, set())

		return (perf_counter_ns() - started) / cls._count / 1000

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

	# Submit identical asynchronous calls from one competing producer.
	# ----------------------------------------------------------------------
	@classmethod
	def _produce(cls, thread, barrier):
		get_result = getattr(a.Future, 'get_result', None) or a.Future.result
		barrier.wait(timeout=10)
		for _ in range(cls._count // cls._producers):
			assert get_result(thread.run(cls._await_value), timeout=5) == 1

	# Measure aggregate throughput, excluding producer and destination startup.
	# ----------------------------------------------------------------------
	@classmethod
	def _measure_contention(cls, thread):
		barrier = Barrier(cls._producers + 1)
		with ThreadPoolExecutor(max_workers=cls._producers) as executor:
			workers = [executor.submit(cls._produce, thread, barrier) for _ in range(cls._producers)]
			started = perf_counter_ns()
			barrier.wait(timeout=10)

			for worker in workers:
				worker.result(timeout=30)

		return (perf_counter_ns() - started) / cls._count / 1000

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Compare all four paths using identical values and completion requirements.
	# ----------------------------------------------------------------------
	@classmethod
	def test_execution(cls):
		thread = a.Thread()
		thread.start()

		try:
			get_result = getattr(a.Future, 'get_result', None) or a.Future.result
			values = {}
			for name, operation in (('sync', cls._value), ('async', cls._await_value)):
				get_result(thread.run(operation), timeout=5)
				values['local ' + name]  = get_result(thread.run(cls._measure_local, thread, operation), timeout=30)
				values['remote ' + name] = cls._measure_remote(thread, operation)
			values['remote async contended'] = cls._measure_contention(thread)
		finally:
			thread.stop()

		for name, wait in (('all', a.await_all), ('first', a.await_first)):
			for ready in (True, False):
				values[f'group {name} {ready}'] = asyncio.run(cls._measure_groups(wait, ready))

		print('THREAD_BENCHMARK ' + json.dumps(values), flush=True)
