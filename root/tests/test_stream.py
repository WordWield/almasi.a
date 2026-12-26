# ==============================================================================
# TEST STREAM
# ==============================================================================
# PURPOSE:
# Verify the passive channel independently of file storage.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Native tests of admission, delivery and completion.
# Delegates: Execution and waiting to the existing asynchronous runtime.
# ==============================================================================

import asyncio

from unittest import TestCase

from almasi import a


class TestStream(a.Tester):

	# Verify admission, FIFO, terminal errors and one consumer.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _check_channel():
		stream = a.Stream(int)
		stream(1)
		with TestCase().assertRaises(TypeError):
			stream('invalid')

		for error in ('invalid', StopIteration(), StopAsyncIteration()):
			with TestCase().assertRaises(TypeError):
				stream.end(error)

		stream(2)
		failure = ValueError('original')
		stream.end(failure)
		stream.end('ignored')

		with TestCase().assertRaises(RuntimeError):
			stream(3)

		iterator = aiter(stream)
		assert await anext(iterator) == 1

		with TestCase().assertRaises(RuntimeError):
			await anext(aiter(stream))

		assert await anext(iterator) == 2
		with TestCase().assertRaises(ValueError) as caught:
			await anext(iterator)
		assert caught.exception is failure

		with TestCase().assertRaises(RuntimeError):
			await anext(aiter(stream))

	# Verify asynchronous delivery and normal end without a polling loop.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _check_waiting():
		stream   = a.Stream()
		iterator = aiter(stream)
		pending  = asyncio.create_task(anext(iterator))

		await asyncio.sleep(0)
		assert not pending.done()
		stream(b'first')
		assert await asyncio.wait_for(pending, 1) == b'first'

		pending = asyncio.create_task(anext(iterator))
		await asyncio.sleep(0)
		assert not pending.done()
		stream.end()
		stream.end()

		with TestCase().assertRaises(StopAsyncIteration):
			await asyncio.wait_for(pending, 1)

	# Verify a consumer observes the original cancellation exception.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _check_cancellation():
		stream = a.Stream()
		error  = asyncio.CancelledError()
		stream.end(error)

		with TestCase().assertRaises(asyncio.CancelledError) as caught:
			await anext(aiter(stream))

		assert caught.exception is error

	# Run the native channel contract.
	# ----------------------------------------------------------------------
	@classmethod
	def test_contract(cls):
		with TestCase().assertRaises(TypeError):
			a.Stream(None)

		asyncio.run(cls._check_channel())
		asyncio.run(cls._check_waiting())
		asyncio.run(cls._check_cancellation())
