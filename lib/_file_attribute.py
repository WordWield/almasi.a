# ==============================================================================
# FILE ATTRIBUTE
# ==============================================================================
# PURPOSE:
# Measure observation of cached file values through native descriptor dispatch.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Experimental interception of named file bindings.
# Delegates: Value storage and invalidation to the existing namespace cache.
# ==============================================================================

from .file import File


class _FileAttribute:

	_record = None

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Identify the existing namespace binding intercepted by this descriptor.
	# ----------------------------------------------------------------------
	def __init__(self, name):
		self._name = name

	# Return the existing cached value and record its actual supplying file.
	# ----------------------------------------------------------------------
	def __get__(self, instance, owner):
		result = self

		if instance is not None:
			state = instance.__dict__

			if self._name in state:
				result = state[self._name]
				record = _FileAttribute._record

				if record is not None and self._name in state['__cached_names__']:
					child = state['__children__'].get(self._name)

					if child is None and '__name__' in state:
						for layer in instance.__instances__():
							child = layer.__children__.get(self._name)
							if child is not None: break

					if isinstance(child, File):
						record(child.get_path())
			else:
				raise AttributeError(self._name)

		return result

	# Preserve ordinary assignments to names shared by unrelated instances.
	# ----------------------------------------------------------------------
	def __set__(self, instance, value):
		instance.__dict__[self._name] = value

	# Preserve ordinary deletion without adding a second value cache.
	# ----------------------------------------------------------------------
	def __delete__(self, instance):
		if self._name in instance.__dict__:
			del instance.__dict__[self._name]
		else:
			raise AttributeError(self._name)

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Intercept later reads of a realized file without changing directory lookup.
	# ----------------------------------------------------------------------
	@staticmethod
	def _install(namespace, name, file):
		owner = type(namespace)

		if not isinstance(getattr(owner, name, None), _FileAttribute):
			setattr(owner, name, _FileAttribute(name))

		record = _FileAttribute._record

		if record is not None:
			record(file.get_path())
