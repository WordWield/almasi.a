# ==============================================================================
# JSON PLUGIN
# ==============================================================================
# PURPOSE:
# Read and write JSON data in the filesystem namespace.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Format-specific path resolution and content conversion.
# Delegates: Carrier identity to File and namespace caching to the library.
# ==============================================================================

import os
import json

from functools import partial

from almasi import a


class Json(a.Plugin):

	EXTENSIONS = ('json',)

	# Resolve data file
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

		return file_path, os.path.splitext(file_path)[1].lstrip('.') if file_path is not None else None

	# Resolve data carrier
	# source_lib owns the file being loaded; self.lib owns this loader.
	# ----------------------------------------------------------------------
	def __call__(self, name, parent_path, parent_route, source_lib):
		file_path, ext = self.__resolve__(name, parent_path)
		route          = f'{parent_route}.{name}'
		file           = None

		if file_path is not None:
			file = self.lib.File(
				source_lib, file_path, route,
				partial(self.read, file_path, ext),
				partial(os.path.getmtime, file_path)
			)

		return file

	# Read and decode the JSON file.
	# ----------------------------------------------------------------------
	def read(
		self,
		file_path,  # Physical path of the JSON file.
		ext         # Resolved file extension.
	):
		value = None

		if file_path is not None:
			with open(file_path, 'r', encoding='utf-8') as file:
				content = file.read()

			if content.strip() == '':
				raise ValueError(f'Data file `{file_path}` is empty')

			try:
				value = json.loads(content)
			except json.JSONDecodeError as error:
				raise ValueError(f'Invalid JSON in `{file_path}`: {error}') from error

		return value

	# Serialize data into a JSON file.
	# ----------------------------------------------------------------------
	def write(self, path, value):
		with open(path, 'w', encoding='utf-8') as file:
			json.dump(value, file, indent=2, ensure_ascii=False)
			file.write('\n')
