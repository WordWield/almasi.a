# ==============================================================================
# INSTALLER
# ==============================================================================
# PURPOSE:
# Define the reversible instrumentation contract for source managers.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Installation and removal interface and fatal failure policy.
# Delegates: Instrumentation and active-scope state to concrete installers.
# ==============================================================================

from almasi import a


class Installer(a.Module):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Activate instrumentation with the source's identity recording callable.
	# ----------------------------------------------------------------------
	@classmethod
	def _install(cls, record):
		raise NotImplementedError

	# Release instrumentation after the corresponding active scope ends.
	# ----------------------------------------------------------------------
	@classmethod
	def _uninstall(cls):
		raise NotImplementedError

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Activate instrumentation or terminate the process on failure.
	# ----------------------------------------------------------------------
	@classmethod
	def install(cls, record):
		cls.__succeed_or_fail__(cls._install, record)

	# Restore instrumentation or terminate the process on failure.
	# ----------------------------------------------------------------------
	@classmethod
	def uninstall(cls):
		cls.__succeed_or_fail__(cls._uninstall)
