# ==============================================================================
# TEST CERTIFICATE
# ==============================================================================
# PURPOSE:
# Verify certificate issuance arguments and refusal of unsafe destinations.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Service contract and native process boundary assertions.
# Delegates: Cryptographic signing to mkcert in native acceptance.
# ==============================================================================

import asyncio
import os
import subprocess
import tempfile
from unittest.mock import AsyncMock, patch

from almasi import a


class TestCertificate(a.Tester):

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Refuse to create an untrusted authority or overwrite existing credentials.
	# ----------------------------------------------------------------------
	@classmethod
	def test_issue_refuses_invalid_inputs(cls):
		with tempfile.TemporaryDirectory() as directory:
			cert_path = os.path.join(directory, 'cert.pem')
			key_path  = os.path.join(directory, 'key.pem')

			with patch('asyncio.create_subprocess_exec', new_callable=AsyncMock) as execute:
				try:
					asyncio.run(a.services.Certificate.issue('helm.localhost', directory, cert_path, key_path))
				except FileNotFoundError:
					assert not execute.called
				else:
					assert False, 'Missing CA accepted'

				for name in ('rootCA.pem', 'rootCA-key.pem', 'cert.pem'):
					with open(os.path.join(directory, name), 'w') as stream:
						stream.write('preserve')

				try:
					asyncio.run(a.services.Certificate.issue('helm.localhost', directory, cert_path, key_path))
				except FileExistsError:
					assert not execute.called
				else:
					assert False, 'Existing certificate accepted'

				with open(cert_path) as stream:
					assert stream.read() == 'preserve'

				try:
					asyncio.run(a.services.Certificate.issue('*.localhost', directory, cert_path, key_path))
				except ValueError:
					assert not execute.called
				else:
					assert False, 'Wildcard accepted'

	# Verify explicit authority selection and propagation of native signing failure.
	# ----------------------------------------------------------------------
	@classmethod
	def test_issue_native_failure(cls):
		with tempfile.TemporaryDirectory() as directory:
			cert_path = os.path.join(directory, 'cert.pem')
			key_path  = os.path.join(directory, 'key.pem')

			for name in ('rootCA.pem', 'rootCA-key.pem'):
				with open(os.path.join(directory, name), 'w') as stream:
					stream.write('fixture')

			with patch('asyncio.create_subprocess_exec', new_callable=AsyncMock) as execute:
				process = execute.return_value
				process.communicate = AsyncMock(return_value=(None, b'issuance failed'))
				process.returncode  = 1

				try:
					asyncio.run(a.services.Certificate.issue('helm.localhost', directory, cert_path, key_path))
				except subprocess.CalledProcessError as error:
					assert error.stderr == b'issuance failed'
				else:
					assert False, 'Native error suppressed'

				assert execute.call_args.args == (
					'mkcert', '-cert-file', cert_path, '-key-file', key_path, '--', 'helm.localhost'
				)
				assert execute.call_args.kwargs['env']['CAROOT'] == directory
				assert not os.path.exists(cert_path)
				assert not os.path.exists(key_path)
