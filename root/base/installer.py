# ==============================================================================
# INSTALLER
# ==============================================================================
# PURPOSE:
# Define the reversible instrumentation contract for source managers.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Installation and removal interface.
# Delegates: Instrumentation and active-scope state to concrete installers.
# ==============================================================================

from almasi import a


class Installer(a.Module):

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Activate instrumentation with the source's identity recording callable.
	# ----------------------------------------------------------------------
	@classmethod
	def install(cls, record):
		raise NotImplementedError

	# Release instrumentation after the corresponding active scope ends.
	# ----------------------------------------------------------------------
	@classmethod
	def uninstall(cls):
		raise NotImplementedError
