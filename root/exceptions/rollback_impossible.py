# ==============================================================================
# ROLLBACK IMPOSSIBLE
# ==============================================================================
# PURPOSE:
# Identify a function whose effects cannot be admitted for automatic rollback.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Identity of the admission failure.
# Delegates: Message and chaining to Python Exception.
# ==============================================================================


class RollbackImpossible(Exception):
	'''Indicate that rollback cannot be guaranteed before execution.'''
