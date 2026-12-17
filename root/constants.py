# ==============================================================================
# CONSTANTS
# ==============================================================================
# PURPOSE:
# Extend library defaults with explicit process configuration.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Secure configuration reading and instance-level overrides.
# Delegates: Canonical identity and initialization lifecycle to Singleton.
# ==============================================================================

import os
import re
import stat

from dotenv.parser import parse_stream

from almasi import a


class Constants(a.Singleton):

	_KEY_PATTERN = r'[A-Z][A-Z0-9_]*'                           # Configuration keys cannot shadow framework members.
	_OPEN_FLAGS  = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK  # Open only without following links or blocking on special files.

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Read a private configuration file once, overriding declared defaults.
	# ----------------------------------------------------------------------
	def initialize(
		self,
		env_path : str  # Path to the configuration file.
	) -> None:
		self.__dict__.update(self.read(env_path))

	# Read private configuration independently of any initialized application.
	# ----------------------------------------------------------------------
	@classmethod
	def read(
		cls,
		env_path : str  # Path to the configuration file.
	) -> dict[str, str]:
		path   = os.path.abspath(os.path.expanduser(env_path))
		values = {}

		with os.fdopen(os.open(path, cls._OPEN_FLAGS), 'r', encoding='utf-8') as file:
			mode       = os.fstat(file.fileno()).st_mode
			is_private = stat.S_ISREG(mode) and not mode & (stat.S_IRWXG | stat.S_IRWXO)

			if is_private:
				try:
					for binding in parse_stream(file):
						has_key  = binding.key is not None
						is_valid = not binding.error and (not has_key or (
							re.fullmatch(cls._KEY_PATTERN, binding.key) is not None and binding.value is not None
						))

						if is_valid:
							if has_key:
								values[binding.key] = binding.value
						else:
							raise ValueError(f'Invalid configuration in {path}, line {binding.original.line}')
				except UnicodeError:
					raise ValueError(f'Invalid UTF-8 configuration in {path}') from None
			else:
				raise PermissionError(f'Expected a private regular configuration file: {path}')

		return values
