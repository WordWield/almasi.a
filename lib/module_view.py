# ==============================================================================
# MODULE VIEW
# ==============================================================================
# PURPOSE:
# Select loaded Python components by their required Almasi module type.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Python source and module type selection.
# Delegates: Discovery, loading and observation to View.
# ==============================================================================

from .view import View


class ModuleView(View):

	_module_type = None  # Required type of each selected Python component.

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Apply the module type constraint to the common filesystem projection.
	# ----------------------------------------------------------------------
	def __init__(
		self,
		directory,       # Namespace containing Python components.
		module_type,     # Required module type.
		on_change = None,  # Optional change callback.
		recursive = False  # Include nested Python sources when True.
	):
		self._module_type = module_type
		super().__init__(directory, self._is_python_source, on_change, recursive)

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Exclude directories and non-Python files before loading components.
	# ----------------------------------------------------------------------
	@staticmethod
	def _is_python_source(item):
		return not item.is_directory() and item.get_name().endswith('.py')

	# Accept either a matching class or a matching singleton instance.
	# ----------------------------------------------------------------------
	def _is_selected_value(self, value):
		return issubclass(value, self._module_type) if isinstance(value, type) else isinstance(value, self._module_type)
