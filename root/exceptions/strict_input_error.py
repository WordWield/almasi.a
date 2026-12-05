# ==============================================================================
# STRICT INPUT ERROR
# ==============================================================================
# PURPOSE:
# Identify a failure to bind or convert a Strict method's input.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: The identity of this Strict failure.
# Delegates: Message and exception chaining to Python's TypeError.
# ==============================================================================


class StrictInputError(TypeError):
	'''Identify a failure to bind or convert a Strict method's input.'''
