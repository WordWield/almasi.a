# ==============================================================================
# PERSISTENT LIFECYCLE
# ==============================================================================
# PURPOSE:
# Manage resources whose existence is independent of their active lifetime.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Creation and ordered destruction.
# Delegates: Activation and release to Lifecycle.
# ==============================================================================

from .lifecycle import Lifecycle


class PersistentLifecycle(Lifecycle):

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Create a resource independently of its activation.
	# ----------------------------------------------------------------------
	async def create(
		self,
		*args,    # Resource creation arguments.
		**kwargs  # Resource creation options.
	) -> None:
		await self.__create__(*args, **kwargs)

	# Release the resource before permanently destroying it.
	# ----------------------------------------------------------------------
	async def destroy(self) -> None:
		await self.stop()
		await self.__destroy__()
