# ==============================================================================
# TEST CONSTANTS
# ==============================================================================
# PURPOSE:
# Verify native configuration inheritance, precedence and failure isolation.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Temporary configuration fixtures and acceptance assertions.
# Delegates: Configuration and lifecycle to the actual Core components.
# ==============================================================================

import os
import tempfile

from unittest import TestCase

from almasi import a


class TestConstants(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Write a configuration fixture with explicit access permissions.
	# ----------------------------------------------------------------------
	@staticmethod
	def _write(path, content, mode=0o600):
		with open(path, 'w', encoding='utf-8') as file:
			file.write(content)
		os.chmod(path, mode)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Preserve inherited defaults and independent concrete singleton identity.
	# ----------------------------------------------------------------------
	@classmethod
	def test_precedence_and_identity(cls):
		class Parent(a.Constants):
			OWNER = 'default'
			KEEP  = 'retained'

		class Child(Parent):
			OWNER = 'child-default'

		assert a.Constants is a.Constants
		parent = Parent()
		child  = Child()
		before = dict(os.environ)

		with tempfile.TemporaryDirectory() as directory:
			path  = os.path.join(directory, 'parent.env')
			other = os.path.join(directory, 'child.env')

			cls._write(path, 'OWNER=parent\nEXTRA="two words"\nLITERAL=${HOME}\nEMPTY=\n')
			cls._write(other, 'OWNER=child\nEXTRA=other\n')
			assert a.Constants.read(other) == {'OWNER': 'child', 'EXTRA': 'other'}
			values = parent.read(path)
			assert values == {'OWNER': 'parent', 'EXTRA': 'two words', 'LITERAL': '${HOME}', 'EMPTY': ''}
			assert parent.OWNER == 'default' and child.OWNER == 'child-default'
			values['OWNER'] = 'not applied'
			assert parent.read(path)['OWNER'] == 'parent'
			parent.initialize(path)
			child.initialize(other)
			cls._write(path, 'OWNER=changed\n')

			assert parent is Parent() and child is Child()
			assert parent is not child
			assert parent.OWNER == 'parent' and child.OWNER == 'child'
			assert Parent.OWNER == 'default' and Child.OWNER == 'child-default'
			assert parent.KEEP == child.KEEP == 'retained'
			assert parent.EXTRA == 'two words' and child.EXTRA == 'other'
			assert parent.LITERAL == '${HOME}' and parent.EMPTY == ''
			assert dict(os.environ) == before

			with TestCase().assertRaises(RuntimeError):
				parent.initialize(path)

			assert parent.read(path) == {'OWNER': 'changed'}
			assert parent.read(other) == {'OWNER': 'child', 'EXTRA': 'other'}
			assert parent.OWNER == 'parent' and child.OWNER == 'child'

	# Reject invalid files before publishing any configuration, then retry.
	# ----------------------------------------------------------------------
	@classmethod
	def test_invalid_configuration_and_retry(cls):
		class Configuration(a.Constants):
			OWNER = 'default'

		config = Configuration()
		check  = TestCase()

		with tempfile.TemporaryDirectory() as directory:
			path = os.path.join(directory, 'config.env')

			with check.assertRaises(FileNotFoundError):
				config.read(path)

			with check.assertRaises(FileNotFoundError) as error:
				config.initialize(path)
			assert path in str(error.exception)

			cls._write(path, 'OWNER=secret-test-value\ninvalid-key=bad\n')
			with check.assertRaises(ValueError) as error:
				config.initialize(path)
			assert path in str(error.exception)
			assert 'secret-test-value' not in str(error.exception)
			assert config.OWNER == 'default'

			for content in ('OWNER=bad\nBARE\n', 'OWNER=bad\nBAD=\x22unclosed\n'):
				cls._write(path, content)
				with check.assertRaises(ValueError):
					config.read(path)
				with check.assertRaises(ValueError):
					config.initialize(path)
				assert config.OWNER == 'default'

			cls._write(path, 'OWNER=bad\n', mode=0o644)
			with check.assertRaises(PermissionError):
				config.read(path)
			with check.assertRaises(PermissionError) as error:
				config.initialize(path)
			assert path in str(error.exception)
			assert config.OWNER == 'default'

			cls._write(path, 'OWNER=good\n')
			link = os.path.join(directory, 'link.env')
			os.symlink(path, link)
			with check.assertRaises(OSError):
				config.read(link)
			with check.assertRaises(OSError) as error:
				config.initialize(link)
			assert link in str(error.exception)

			with open(path, 'wb') as file:
				file.write(b'OWNER=\xff\n')

			with check.assertRaises(ValueError):
				config.read(path)
			with check.assertRaises(ValueError):
				config.initialize(path)

			cls._write(path, 'OWNER=good\n')
			assert config.read(path) == {'OWNER': 'good'}
			assert config.OWNER == 'default'
			config.initialize(path)
			assert config.OWNER == 'good'


if __name__ == '__main__':
	TestConstants.run()
