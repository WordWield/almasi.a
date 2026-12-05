# ==============================================================================
# FUTURE
# ==============================================================================
# PURPOSE:
# Make operation results available to synchronous and asynchronous callers.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Asynchronous waiting.
# Delegates: Result state, cancellation and synchronous waiting to Future.
# ==============================================================================

import asyncio

from concurrent.futures import Future as NativeFuture


class Future(NativeFuture):

	# Wait without blocking the event loop of an asynchronous caller.
	# ----------------------------------------------------------------------
	def __await__(self):
		return asyncio.wrap_future(self).__await__()
