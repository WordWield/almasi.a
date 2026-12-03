# ==============================================================================
# STRICT
# ==============================================================================
# PURPOSE:
# Execute public methods using their declared input and output types.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Declaration validation, binding and symmetric checked execution.
# Delegates: Reflection to Module and value conversion to Annotation.
# ==============================================================================

import inspect
from functools import wraps

from almasi import a


class Strict(a.Module):

	# ======================================================================
	# FRAMEWORK METHODS
	# ======================================================================

	# Check new public declarations before making the class available.
	# ----------------------------------------------------------------------
	def __init_subclass__(cls, **kwargs):
		super().__init_subclass__(**kwargs)

		for name, declaration in tuple(vars(cls).items()):
			if cls.__is_public_method__(name):
				signature     = cls.__get_method_signature__(name)
				is_descriptor = signature['declaration'] != 'instancemethod'
				method        = declaration.__func__ if is_descriptor else declaration

				is_typed = (
					all('type' in parameter for parameter in signature['inputs'].values())
					and 'type' in signature['output']
				)

				if is_typed:
					signature   = cls._prepare_signature(signature)
					wrapped     = cls._decorate_method(method, signature)
					declaration = type(declaration)(wrapped) if is_descriptor else wrapped

					cls.__signatures__[name] = signature
					setattr(cls, name, declaration)
				else:
					raise TypeError(f'Incomplete annotations: {cls.__name__}.{name}')

	# Convert a value at either boundary without replacing a compatible value.
	# ----------------------------------------------------------------------
	@classmethod
	def __cast_in__(cls, annotation, value):
		declaration = a.Annotation(annotation)
		return value if declaration.matches(value) else declaration.cast(value)

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Allow subclasses to complete the declared contract before wrapping a method.
	# ----------------------------------------------------------------------
	@classmethod
	def _prepare_signature(cls, signature):
		return signature

	# Bind and convert the input before executing any application code.
	# ----------------------------------------------------------------------
	@classmethod
	def _cast_arguments(cls, bind, signature, args, kwargs):
		try:
			bound = bind(*args, **kwargs)
			bound.apply_defaults()

			for name, parameter in signature['inputs'].items():
				value      = bound.arguments[name]
				annotation = parameter['type']
				kind       = parameter.get('kind')

				if kind == 'var_positional':
					value = tuple(cls.__cast_in__(annotation, item) for item in value)
				elif kind == 'var_keyword':
					value = {key: cls.__cast_in__(annotation, item) for key, item in value.items()}
				elif value is not None or parameter.get('default', a.Undefined) is not None:
					value = cls.__cast_in__(annotation, value)

				bound.arguments[name] = value
		except (TypeError, ValueError, OverflowError) as error:
			raise a.exceptions.StrictInputError(str(error)) from error

		return bound

	# Convert the completed result without classifying errors from the method body.
	# ----------------------------------------------------------------------
	@classmethod
	def _cast_output(cls, signature, output):
		try:
			result = cls.__cast_in__(signature['output']['type'], output)
		except (TypeError, ValueError, OverflowError) as error:
			raise a.exceptions.StrictOutputError(str(error)) from error

		return result

	# Preserve native binding, coroutine identity and declaration metadata.
	# ----------------------------------------------------------------------
	@classmethod
	def _decorate_method(cls, method, signature):
		bind = inspect.signature(method).bind

		if signature['is_async']:
			@wraps(method)
			async def wrapped(*args, **kwargs):
				bound  = cls._cast_arguments(bind, signature, args, kwargs)
				output = await method(*bound.args, **bound.kwargs)
				return cls._cast_output(signature, output)
		else:
			@wraps(method)
			def wrapped(*args, **kwargs):
				bound  = cls._cast_arguments(bind, signature, args, kwargs)
				output = method(*bound.args, **bound.kwargs)
				return cls._cast_output(signature, output)

		wrapped.__signature__ = signature

		return wrapped
