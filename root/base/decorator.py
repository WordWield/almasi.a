# ==============================================================================
# DECORATOR
# ==============================================================================
# PURPOSE:
# Let a declarative Almasi decorator be applied with or without arguments.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: The two native forms of decorator construction.
# Delegates: Method transformation and configuration to concrete decorators.
# ==============================================================================

from inspect import isfunction

from almasi import a


class Decorator(a.Module):

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Apply a bare decorator immediately or prepare a configured decorator.
	# ----------------------------------------------------------------------
	def __new__(
		cls,
		*args,    # The bare function or positional decorator configuration.
		**kwargs  # Named decorator configuration.
	):
		instance = super().__new__(cls)

		if len(args) == 1 and not kwargs and isfunction(args[0]):
			instance.__init__()
			result = instance(args[0])
		else:
			result = instance

		return result

	# Transform the declaration according to the concrete decorator's intent.
	# ----------------------------------------------------------------------
	def __call__(
		self,
		method  # Function receiving the decorator.
	):
		raise NotImplementedError
