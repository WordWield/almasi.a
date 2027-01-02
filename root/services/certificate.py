# ==============================================================================
# CERTIFICATE
# ==============================================================================
# PURPOSE:
# Issue locally trusted development certificates using an explicit authority.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Certificate issuance and failure cleanup.
# Delegates: Signing and private key generation to mkcert.
# ==============================================================================

import asyncio
import os
import re

from contextlib import suppress

from almasi import a


class Certificate(a.Singleton):

	_EXECUTABLE = 'mkcert'                        # Native development certificate issuer.
	_CA_FILES   = ('rootCA.pem', 'rootCA-key.pem')  # Existing authority material.
	_TIMEOUT    = 30                              # Bound the native signing operation.
	_HOSTNAME   = re.compile(                     # Exact ASCII DNS name, without wildcards.
		r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?'
		r'(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*'
	)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Issue one exact-name certificate without creating or trusting a new CA.
	# ----------------------------------------------------------------------
	async def issue(
		self,
		hostname     : str,  # Exact DNS name to certify.
		ca_directory : str,  # Directory containing the existing CA pair.
		cert_path    : str,  # Unoccupied absolute certificate destination.
		key_path     : str   # Unoccupied absolute private key destination.
	) -> None:
		paths = (cert_path, key_path)

		if isinstance(hostname, str) and len(hostname) <= 253 and self._HOSTNAME.fullmatch(hostname):
			if os.path.isabs(ca_directory) and all(
				os.path.isfile(os.path.join(ca_directory, name)) for name in self._CA_FILES
			):
				distinct = os.path.realpath(cert_path) != os.path.realpath(key_path)

				if distinct and all(os.path.isabs(path) for path in paths):
					if not any(os.path.lexists(path) for path in paths):
						process = await asyncio.create_subprocess_exec(
							self._EXECUTABLE, '-cert-file', cert_path, '-key-file', key_path, '--', hostname,
							env    = dict(os.environ, CAROOT=ca_directory),
							stdout = asyncio.subprocess.DEVNULL,
							stderr = asyncio.subprocess.PIPE
						)

						try:
							_, stderr = await asyncio.wait_for(process.communicate(), self._TIMEOUT)
							if process.returncode == 0:
								for path in paths:
									if not os.path.isfile(path):
										raise RuntimeError('mkcert did not produce the certificate pair')
							else:
								raise RuntimeError(stderr.decode(errors='replace').strip())
						except BaseException:
							if process.returncode is None:
								with suppress(ProcessLookupError):
									process.kill()
								await process.communicate()
							for path in paths:
								with suppress(FileNotFoundError):
									os.unlink(path)
							raise
					else:
						raise FileExistsError('Certificate destinations must be unoccupied')
				else:
					raise ValueError('Expected distinct absolute certificate destinations')
			else:
				raise FileNotFoundError('Expected an existing mkcert authority')
		else:
			raise ValueError('Expected an exact DNS hostname')
