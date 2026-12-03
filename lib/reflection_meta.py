# ==============================================================================
# REFLECTION META
# ==============================================================================
# PURPOSE:
# Resolve Python source modules from class namespaces.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Python module lookup without library-specific conventions.
# Delegates: Interpretation of module metadata to its consumers.
# ==============================================================================

import sys


class ReflectionMeta(type):

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Give every reflected class its own signature cache before subclass hooks run.
	# ----------------------------------------------------------------------
	def __new__(
		mcls,
		name,       # Class name.
		bases,      # Direct base classes.
		namespace,  # Class declaration namespace.
		**kwargs    # Class creation options.
	):
		namespace['__signatures__'] = {}

		return super().__new__(mcls, name, bases, namespace, **kwargs)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Get module object
	# ----------------------------------------------------------------------
	@classmethod
	def module(mcls, namespace):
		return sys.modules.get(namespace.get('__module__'))
