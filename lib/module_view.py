# ==============================================================================
# MODULE VIEW
# ==============================================================================
# PURPOSE:
# Select loaded Python components by their required Almasi module type.
# ==============================================================================

from .view import View


class ModuleView(View):

	# Apply the module type constraint to the common filesystem projection.
	# ----------------------------------------------------------------------
	def __init__(self, directory, module_type, on_change=None):
		self._module_type = module_type
		super().__init__(directory, '*.py', on_change)

	# Accept either a matching class or a matching singleton instance.
	# ----------------------------------------------------------------------
	def _select_value(self, value):
		return issubclass(value, self._module_type) if isinstance(value, type) else isinstance(value, self._module_type)
