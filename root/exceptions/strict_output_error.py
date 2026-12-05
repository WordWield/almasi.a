# ==============================================================================
# STRICT OUTPUT ERROR
# ==============================================================================
# PURPOSE:
# Identify a failure to convert a Strict method's result.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: The identity of this Strict failure.
# Delegates: Message and exception chaining to Python's TypeError.
# ==============================================================================


class StrictOutputError(TypeError):
	'''Identify a failure to convert a Strict method's result.'''
