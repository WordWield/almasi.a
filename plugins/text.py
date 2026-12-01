# ==============================================================================
# TEXT PLUGIN
# ==============================================================================
# PURPOSE:
# Read and write UTF-8 text in the filesystem namespace.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Format-specific path resolution and content conversion.
# Delegates: Carrier identity to File and namespace caching to the library.
# ==============================================================================

import os

from functools import partial

from almasi import a


class Text(a.Plugin):

	EXTENSIONS = ('txt', 'log', 'md', 'js', 'css', 'html')

	# Resolve text file
	# ----------------------------------------------------------------------
	def __resolve__(self, name, parent_path):
		file_path = None
		names     = [name] if os.path.splitext(name)[1] else [name, self.lib.String.camel_to_snake(name)]

		for base_name in names:
			extension  = os.path.splitext(base_name)[1].lstrip('.')
			candidates = []

			if extension in self.EXTENSIONS:
				candidates = [base_name]
			elif not extension:
				candidates = [f'{base_name}.{ext}' for ext in self.EXTENSIONS]

			for candidate in candidates:
				current_path = os.path.join(parent_path, candidate)
				if os.path.isfile(current_path):
					file_path = current_path
					break

			if file_path is not None:
				break

		return file_path

	# Resolve text carrier
	# source_lib owns the file being loaded; self.lib owns this loader.
	# ----------------------------------------------------------------------
	def __call__(self, name, parent_path, parent_route, source_lib):
		file_path = self.__resolve__(name, parent_path)
		route     = f'{parent_route}.{name}'
		file      = None

		if file_path is not None:
			file = self.lib.File(
				source_lib, file_path, route,
				partial(self.read, file_path),
				partial(os.path.getmtime, file_path)
			)

		return file

	# Read UTF-8 text from the file.
	# ----------------------------------------------------------------------
	def read(
		self,
		file_path  # Physical path of the UTF-8 text file.
	):
		value = None

		if file_path is not None:
			with open(file_path, 'r', encoding='utf-8') as file:
				value = file.read()

		return value

	# Write UTF-8 text.
	# ----------------------------------------------------------------------
	def write(self, path, value):
		if isinstance(value, str):
			with open(path, 'w', encoding='utf-8') as file:
				file.write(value)
		else:
			raise TypeError('Text content must be a string')
