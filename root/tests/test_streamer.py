# ==============================================================================
# TEST STREAMER
# ==============================================================================
# PURPOSE:
# Verify typed transformation and independent concurrent streams.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Native Streamer contract checks.
# Delegates: Execution and channel delivery to Core.
# ==============================================================================

from unittest import TestCase

from almasi import a


class TestStreamer(a.Tester):

	class Decode(a.Streamer):

		def __process__(self, data: bytes) -> str:
			return data.decode()

	class Invalid(a.Streamer):

		def __process__(self, data):
			return data

	class Stateful(a.Streamer):

		executions = None  # Test witness of each admitted transfer.
		lifetimes  = None  # Test witness of each independent worker's termination.

		# Keep model-like state and execution lifetime inside the generator.
		# ----------------------------------------------------------------------
		async def __process__(self, stream: bytes) -> str:
			worker_thread   = a.Thread()
			lifetime_future = worker_thread.start()

			try:
				self.executions[stream] = a.Future.get_current()
				self.lifetimes[stream]  = lifetime_future
				count = 0

				async for data in stream:
					count += 1

					if data == b'invalid':
						yield data
					else:
						text = await worker_thread.run(data.decode)
						yield f'{count}:{text}'
			finally:
				await worker_thread.astop()

	# Verify validation before admission and independent ordered delivery.
	# ----------------------------------------------------------------------
	@classmethod
	async def _check_transform(cls):
		decode = cls.Decode()
		first  = a.Stream()
		second = a.Stream(bytes)

		assert first.type is bytes
		assert a.Stream(int).type is int
		with TestCase().assertRaises(AttributeError):
			first.type = int

		with TestCase().assertRaises(TypeError):
			decode(a.Stream(int))

		with TestCase().assertRaises(TypeError):
			cls.Invalid()(first)

		one = decode(first)
		two = decode(second)
		assert one.type is str and two.type is str

		first(b'a')
		second(b'b')
		first(b'c')

		one_iterator = aiter(one)
		two_iterator = aiter(two)
		assert await anext(one_iterator) == 'a'
		assert await anext(two_iterator) == 'b'
		assert await anext(one_iterator) == 'c'

		first.end()
		second.end()
		assert [data async for data in one_iterator] == []
		assert [data async for data in two_iterator] == []

	# Verify source and processing failures are visible to the output consumer.
	# ----------------------------------------------------------------------
	@classmethod
	async def _check_failure(cls):
		incoming = a.Stream()
		outgoing = cls.Decode()(incoming)
		failure  = ValueError('source failure')
		incoming(b'ok')
		incoming.end(failure)

		iterator = aiter(outgoing)
		assert await anext(iterator) == 'ok'
		with TestCase().assertRaises(ValueError) as caught:
			await anext(iterator)
		assert caught.exception is failure

		incoming = a.Stream()
		outgoing = cls.Decode()(incoming)
		incoming(b'\xff')
		incoming.end()

		with TestCase().assertRaises(UnicodeDecodeError):
			await anext(aiter(outgoing))

	# Verify independent generator state and cleanup before output termination.
	# ----------------------------------------------------------------------
	@classmethod
	async def _check_stream_processing(cls):
		service = cls.Stateful()
		service.executions = {}
		service.lifetimes  = {}

		first  = a.Stream(bytes)
		second = a.Stream(bytes)

		one = service(first)
		two = service(second)
		assert isinstance(one, a.Stream) and one.type is str
		assert isinstance(two, a.Stream) and two.type is str

		first(b'a')
		second(b'b')
		first(b'c')

		one_iterator = aiter(one)
		two_iterator = aiter(two)

		assert await anext(one_iterator) == '1:a'
		assert await anext(two_iterator) == '1:b'
		assert await anext(one_iterator) == '2:c'
		assert service.executions[first] is not service.executions[second]
		assert service.lifetimes[first] is not service.lifetimes[second]

		first.end()
		assert [data async for data in one_iterator] == []
		assert service.lifetimes[first].is_done()
		assert not service.lifetimes[second].is_done()

		failure = ValueError('source failure')
		second.end(failure)

		try:
			await anext(two_iterator)
		except ValueError as error:
			assert error is failure
			assert service.lifetimes[second].is_done()
		else:
			raise AssertionError('Source error was not propagated')

		incoming = a.Stream(bytes)
		outgoing = service(incoming)
		incoming(b'invalid')

		try:
			await anext(aiter(outgoing))
		except TypeError:
			assert service.lifetimes[incoming].is_done()
		else:
			raise AssertionError('Invalid output type was accepted')
		finally:
			incoming.end()

		incoming = a.Stream(bytes)
		outgoing = service(incoming)
		incoming(b'a')
		iterator = aiter(outgoing)

		assert await anext(iterator) == '1:a'

		execution_future = service.executions[incoming]
		await execution_future.acancel()
		assert execution_future.status == a.Future.CANCELLED
		assert service.lifetimes[incoming].is_done()

		try:
			await anext(iterator)
		except BaseException as error:
			try:
				execution_future.get_result()
			except type(error):
				assert execution_future.status == a.Future.CANCELLED
			else:
				raise AssertionError('Cancelled execution produced a result')
		else:
			raise AssertionError('Cancellation was not propagated')
		finally:
			incoming.end()

		service.executions.clear()
		service.lifetimes.clear()

	# Execute both native transformation contracts on the existing Thread.
	# ----------------------------------------------------------------------
	@classmethod
	def test_contract(cls):
		worker_thread = a.Thread()
		worker_thread.start()

		try:
			worker_thread.run(cls._check_transform).get_result(timeout=10)
			worker_thread.run(cls._check_failure).get_result(timeout=10)
			worker_thread.run(cls._check_stream_processing).get_result(timeout=10)
		finally:
			worker_thread.stop()
