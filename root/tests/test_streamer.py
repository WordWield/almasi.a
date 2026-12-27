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

import asyncio

from unittest import TestCase

from almasi import a


class TestStreamer(a.Tester):

	class Decode(a.Streamer):

		def __process__(self, data: bytes) -> str:
			return data.decode()

	class Invalid(a.Streamer):

		def __process__(self, data):
			return data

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
		assert await asyncio.wait_for(anext(one_iterator), 1) == 'a'
		assert await asyncio.wait_for(anext(two_iterator), 1) == 'b'
		assert await asyncio.wait_for(anext(one_iterator), 1) == 'c'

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
		assert await asyncio.wait_for(anext(iterator), 1) == 'ok'
		with TestCase().assertRaises(ValueError) as caught:
			await asyncio.wait_for(anext(iterator), 1)
		assert caught.exception is failure

		incoming = a.Stream()
		outgoing = cls.Decode()(incoming)
		incoming(b'\\xff')
		incoming.end()

		with TestCase().assertRaises(UnicodeDecodeError):
			await asyncio.wait_for(anext(aiter(outgoing)), 1)

	# Execute the native transformation contract on a running event loop.
	# ----------------------------------------------------------------------
	@classmethod
	def test_contract(cls):
		asyncio.run(cls._check_transform())
		asyncio.run(cls._check_failure())
