# ==============================================================================
# STREAMER
# ==============================================================================
# PURPOSE:
# Transform a typed input stream into an independently consumable output stream.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Type compatibility and the per-call transformation operation.
# Delegates: Element admission to Stream, execution to Thread and processing
# to the concrete service.
# ==============================================================================

from contextlib import aclosing
from inspect    import isasyncgenfunction, signature
from typing     import Any, get_type_hints

from .singleton import Singleton
from .stream    import Stream
from .thread    import Thread


class Streamer(Singleton):

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Start one transformation after validating the declared stream types.
	# ----------------------------------------------------------------------
	def __call__(
		self,
		stream : Stream  # Input channel owned by the caller.
	) -> Stream:
		process     = self.__process__
		parameters  = tuple(signature(process).parameters)
		annotations = get_type_hints(process)

		if len(parameters) == 1:
			input_type  = annotations.get(parameters[0])
			output_type = annotations.get('return')

			if all(isinstance(kind, type) and kind is not Any for kind in (input_type, output_type)):
				if isinstance(stream, Stream) and issubclass(stream.type, input_type):
					result = Stream(output_type)
					Thread.get_current().run(self._transfer, stream, result)
				else:
					raise TypeError('Incompatible input stream type')
			else:
				raise TypeError('Streamer processing requires concrete input and output types')
		else:
			raise TypeError('Streamer processing requires one input parameter')

		return result

	# Define the concrete transformation of an element or an entire stream.
	# ----------------------------------------------------------------------
	def __process__(self, data):
		raise NotImplementedError

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Deliver transformed values in order and forward the terminal outcome.
	# ----------------------------------------------------------------------
	async def _transfer(self, incoming, outgoing):
		try:
			if isasyncgenfunction(self.__process__):
				async with aclosing(self.__process__(incoming)) as iterator:
					async for data in iterator:
						outgoing(data)
			else:
				async for data in incoming:
					outgoing(self.__process__(data))
		except (StopIteration, StopAsyncIteration) as error:
			outgoing.end(RuntimeError('Unexpected iteration termination in Streamer', error))
		except BaseException as error:
			outgoing.end(error)
			raise
		else:
			outgoing.end()
