# ==============================================================================
# TEST GIT
# ==============================================================================
# PURPOSE:
# Verify local Git operations and remote GitHub commands without network writes.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: CLI command and failure contract assertions.
# Delegates: Actual GitHub communication to the Git service.
# ==============================================================================

import asyncio
import os
import subprocess
import sys
import tempfile

from unittest.mock import patch

from almasi import a


class TestGit(a.Tester):

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Run temporary-repository commands without the user's Git hooks.
	# ----------------------------------------------------------------------
	@classmethod
	def _git(cls, directory, *arguments):
		result = subprocess.run(
			['git', '-c', 'core.hooksPath=/dev/null', '-C', directory, *arguments],
			capture_output = True,
			text           = True,
			check          = True
		)

		return result.stdout.strip()

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Resolve the shared Git service without explicit initialization.
	# ----------------------------------------------------------------------
	@classmethod
	def test_service_identity(cls):
		git = a.services.Git

		assert isinstance(git, a.Singleton)
		assert git is a.services.Git
		assert git is type(git)()

	# Verify syntax predicates without authenticating or accessing the network.
	# ----------------------------------------------------------------------
	@classmethod
	def test_configuration_validation(cls):
		git = a.services.Git

		for owner in ('owner', 'A1-b', '0'):
			assert git.is_valid_owner(owner)

		for owner in (None, 7, '', '-owner', 'a_b', 'a/b', 'a b', 'owner\n'):
			assert not git.is_valid_owner(owner)

		for token in ('token', 'ghp_example', '123'):
			assert git.is_valid_token(token)

		for token in (None, 7, '', ' ', 'bad token', 'token\n', 'token\t'):
			assert not git.is_valid_token(token)

	# Verify native stash handles, clean-tree checks and destructive replacement.
	# ----------------------------------------------------------------------
	@classmethod
	def test_replace_local_and_stash(cls):
		git = a.services.Git

		with tempfile.TemporaryDirectory() as directory:
			root     = os.path.realpath(directory)
			origin   = os.path.join(root, 'origin')
			target   = os.path.join(root, 'target')
			checkout = os.path.join(root, 'checkout')

			for path, value in ((origin, 'original'), (target, 'replacement')):
				subprocess.run(['git', 'init', '--quiet', path], check=True)
				cls._git(path, 'config', 'user.name', 'Test')
				cls._git(path, 'config', 'user.email', 'test@example.org')
				cls._git(path, 'config', 'commit.gpgSign', 'false')

				with open(os.path.join(path, 'file.txt'), 'w') as stream:
					stream.write(value)

				asyncio.run(git.commit(path, 'Initial'))

			with patch.object(git, '_to_url', return_value=origin):
				assert asyncio.run(git.replace_local(('owner', 'origin'), checkout)) == checkout

			cls._git(checkout, 'config', 'user.name', 'Test')
			cls._git(checkout, 'config', 'user.email', 'test@example.org')
			cls._git(checkout, 'config', 'commit.gpgSign', 'false')

			assert asyncio.run(git.is_clean(checkout))
			assert asyncio.run(git.stash(checkout)) is None

			filename = os.path.join(checkout, 'file.txt')
			untracked = os.path.join(checkout, 'new.txt')

			with open(filename, 'w') as stream:
				stream.write('first')

			cls._git(checkout, 'add', 'file.txt')

			with open(untracked, 'w') as stream:
				stream.write('untracked')

			assert not asyncio.run(git.is_clean(checkout))

			with patch.object(git, 'clone') as clone:
				try:
					asyncio.run(git.replace_local(('owner', 'target'), checkout))
				except RuntimeError:
					clone.assert_not_called()
				else:
					raise AssertionError('Dirty checkout was accepted for replacement')

			first = asyncio.run(git.stash(checkout))
			assert first == cls._git(checkout, 'rev-parse', 'refs/stash')
			assert asyncio.run(git.is_clean(checkout))

			with open(filename, 'w') as stream:
				stream.write('second')

			second = asyncio.run(git.stash(checkout))
			assert first != second

			asyncio.run(git.unstash(checkout, first))
			assert cls._git(checkout, 'diff', '--cached', '--name-only') == 'file.txt'

			with open(filename) as stream:
				assert stream.read() == 'first'

			with open(untracked) as stream:
				assert stream.read() == 'untracked'

			assert cls._git(checkout, 'stash', 'list', '--format=%H') == second

			third = asyncio.run(git.stash(checkout))
			assert asyncio.run(git.is_clean(checkout))
			asyncio.run(git.unstash(checkout))

			with open(filename) as stream:
				assert stream.read() == 'first'

			assert cls._git(checkout, 'stash', 'list', '--format=%H') == second

			asyncio.run(git.stash(checkout))
			assert asyncio.run(git.is_clean(checkout))

			try:
				asyncio.run(git.unstash(checkout, 'unknown'))
			except LookupError:
				assert cls._git(checkout, 'stash', 'list')
			else:
				raise AssertionError('Unknown stash handle was accepted')

			link = os.path.join(root, 'link')
			os.symlink(checkout, link)

			try:
				asyncio.run(git.replace_local(('owner', 'target'), link))
			except ValueError:
				assert os.path.islink(link)
			else:
				raise AssertionError('Symbolic link was accepted for replacement')

			assert os.path.isdir(checkout)
			assert cls._git(checkout, 'stash', 'list')

			with patch.object(git, '_to_url', return_value=target):
				assert asyncio.run(git.replace_local(('owner', 'target'), checkout)) == checkout

			assert asyncio.run(git.is_clean(checkout))
			assert cls._git(checkout, 'stash', 'list') == ''
			assert cls._git(checkout, 'remote', 'get-url', 'origin') == target
			assert cls._git(checkout, 'rev-parse', 'HEAD') == cls._git(target, 'rev-parse', 'HEAD')

			with open(filename) as stream:
				assert stream.read() == 'replacement'

			assert not os.path.exists(untracked)

	# Reject destructive replacement when Git configuration hides dirty submodules.
	# ----------------------------------------------------------------------
	@classmethod
	def test_dirty_submodule(cls):
		git = a.services.Git

		with tempfile.TemporaryDirectory() as directory:
			directory = os.path.realpath(directory)
			module    = os.path.join(directory, 'module')
			checkout  = os.path.join(directory, 'checkout')

			for path in (module, checkout):
				subprocess.run(['git', 'init', '--quiet', path], check=True)
				cls._git(path, 'config', 'user.name', 'Test')
				cls._git(path, 'config', 'user.email', 'test@example.org')
				cls._git(path, 'config', 'commit.gpgSign', 'false')

				with open(os.path.join(path, 'file.txt'), 'w') as stream:
					stream.write('original')

				cls._git(path, 'add', '.')
				cls._git(path, 'commit', '-qm', 'Initial')

			cls._git(checkout, '-c', 'protocol.file.allow=always', 'submodule', 'add', '--', module, 'child')
			cls._git(checkout, 'commit', '-qm', 'Submodule')
			cls._git(checkout, 'config', 'submodule.child.ignore', 'all')
			assert asyncio.run(git.is_clean(checkout))

			filename = os.path.join(checkout, 'child', 'file.txt')

			with open(filename, 'w') as stream:
				stream.write('uncommitted')

			assert not cls._git(checkout, 'status', '--porcelain', '--untracked-files=all')
			assert not asyncio.run(git.is_clean(checkout))

			with patch.object(git, 'clone') as clone:
				try:
					asyncio.run(git.replace_local(('owner', 'target'), checkout))
				except RuntimeError:
					clone.assert_not_called()
				else:
					raise AssertionError('Dirty submodule was accepted for replacement')

			try:
				asyncio.run(git.stash(checkout))
			except RuntimeError as error:
				assert 'remains dirty' in str(error)
			else:
				raise AssertionError('Dirty submodule was incorrectly stashed')

			with open(filename) as stream:
				assert stream.read() == 'uncommitted'

	# Exercise clone, fast-forward pull and checkout recognition with real Git.
	# ----------------------------------------------------------------------
	@classmethod
	def test_local_checkout(cls):
		git = a.services.Git

		with tempfile.TemporaryDirectory(prefix='almasi_git_test_') as directory:
			origin   = os.path.join(directory, 'origin')
			checkout = os.path.join(directory, 'checkout')

			subprocess.run(['git', 'init', '--quiet', origin], check=True)
			filename = os.path.join(origin, 'example.txt')

			with open(filename, 'w') as stream:
				stream.write('first')

			subprocess.run(['git', '-C', origin, 'add', '.'], check=True)
			commit = [
				'git', '-C', origin,
				'-c', 'user.name=Almasi Test',
				'-c', 'user.email=test@example.test',
				'-c', 'commit.gpgSign=false',
				'-c', f'core.hooksPath={os.devnull}',
				'commit', '--quiet', '-m'
			]
			subprocess.run([*commit, 'Initial'], check=True)

			assert asyncio.run(git.is_cloned(origin))
			assert not asyncio.run(git.is_cloned(checkout))
			with patch.object(git, '_to_url', return_value=origin):
				assert asyncio.run(git.clone('owner', 'repo', checkout)) == checkout
			assert asyncio.run(git.is_cloned(checkout))

			with open(filename, 'w') as stream:
				stream.write('second')

			subprocess.run(['git', '-C', origin, 'add', '.'], check=True)
			subprocess.run([*commit, 'Update'], check=True)

			assert asyncio.run(git.pull(checkout)) == subprocess.check_output(['git', '-C', origin, 'rev-parse', 'HEAD'], text=True).strip()

			with open(os.path.join(checkout, 'example.txt')) as stream:
				assert stream.read() == 'second'

	# Prevent checkout and push hooks from interfering with automated commands.
	# ----------------------------------------------------------------------
	@classmethod
	def test_ignore_hooks(cls):
		git = a.services.Git

		with tempfile.TemporaryDirectory(prefix='almasi_git_hooks_') as directory:
			origin   = os.path.join(directory, 'origin')
			checkout = os.path.join(directory, 'checkout')
			hooks    = os.path.join(directory, 'hooks')
			os.makedirs(hooks)

			for name in ('post-checkout', 'pre-push'):
				path = os.path.join(hooks, name)

				with open(path, 'w') as stream:
					stream.write('#!/bin/sh\nexit 91\n')

				os.chmod(path, 0o755)

			subprocess.run(['git', 'init', '--quiet', origin], check=True)
			subprocess.run([
				'git', '-C', origin,
				'-c', 'user.name=Almasi Test',
				'-c', 'user.email=test@example.test',
				'-c', 'commit.gpgSign=false',
				'-c', f'core.hooksPath={os.devnull}',
				'commit', '--quiet', '--allow-empty', '-m', 'Fixture'
			], check=True)

			environment = {
				'GIT_CONFIG_COUNT'   : '1',
				'GIT_CONFIG_KEY_0'   : 'core.hooksPath',
				'GIT_CONFIG_VALUE_0' : hooks
			}

			with patch.dict(os.environ, environment), patch.object(git, '_to_url', return_value=origin):
				asyncio.run(git.clone('owner', 'repo', checkout))
				assert asyncio.run(git.is_cloned(checkout))

				arguments = ['git', '-C', checkout, 'push', 'origin', 'HEAD:refs/heads/copied']

				blocked = subprocess.run(arguments, capture_output=True, text=True)
				assert blocked.returncode != 0

				asyncio.run(git._run(arguments[3:], path=checkout))

				assert os.environ['GIT_CONFIG_COUNT'] == '1'
				assert os.environ['GIT_CONFIG_VALUE_0'] == hooks

	# Apply the same subprocess environment to GitHub CLI and its Git children.
	# ----------------------------------------------------------------------
	@classmethod
	def test_github_child_environment(cls):
		git = a.services.Git

		with patch.dict(os.environ, {'GIT_CONFIG_COUNT': '0'}):
			with patch('asyncio.create_subprocess_exec') as run:
				run.return_value.returncode = 0
				run.return_value.communicate.return_value = (b'', b'')

				asyncio.run(git._run(['repo', 'create', 'owner/repo', '--private'], executable='gh'))

				assert list(run.call_args.args) == ['gh', 'repo', 'create', 'owner/repo', '--private']

				environment = run.call_args.kwargs['env']
				assert environment['GIT_CONFIG_COUNT'] == '1'
				assert environment['GIT_CONFIG_KEY_0'] == 'core.hooksPath'
				assert environment['GIT_CONFIG_VALUE_0'] == os.devnull
				assert environment['GIT_TERMINAL_PROMPT'] == '0'
				assert environment['GH_PROMPT_DISABLED'] == '1'

	# Apply an explicit token only to a child environment, never global state.
	# ----------------------------------------------------------------------
	@classmethod
	def test_token_environment(cls):
		git = a.services.Git

		with patch.dict(os.environ, {'GH_TOKEN': 'ordinary-test-token', 'GIT_CONFIG_COUNT': '0'}):
			with patch('asyncio.create_subprocess_exec') as run:
				run.return_value.returncode = 0
				run.return_value.communicate.return_value = (b'', b'')

				asyncio.run(git.delete_remote('owner', 'repo', token='scoped-test-token'))

				environment = run.call_args.kwargs['env']
				assert environment['GH_TOKEN'] == 'scoped-test-token'
				assert environment['GIT_CONFIG_COUNT'] == '3'
				assert environment['GIT_CONFIG_KEY_1'] == 'credential.https://github.com.helper'
				assert environment['GIT_CONFIG_VALUE_1'] == ''
				assert environment['GIT_CONFIG_KEY_2'] == 'credential.https://github.com.helper'
				assert environment['GIT_CONFIG_VALUE_2'] == '!gh auth git-credential'
				assert 'scoped-test-token' not in run.call_args.args
				assert os.environ['GH_TOKEN'] == 'ordinary-test-token'
				assert os.environ['GIT_CONFIG_COUNT'] == '0'

				asyncio.run(git.delete_remote('owner', 'repo'))
				assert run.call_args.kwargs['env']['GH_TOKEN'] == 'ordinary-test-token'
				assert run.call_args.kwargs['env']['GIT_CONFIG_COUNT'] == '1'

				run.reset_mock()

				for token in ('', 'invalid token'):
					try:
						asyncio.run(git.delete_remote('owner', 'repo', token=token))
					except ValueError:
						run.assert_not_called()
					else:
						assert False, 'Invalid token was accepted'

	# Keep source authentication separate from destination administration.
	# ----------------------------------------------------------------------
	@classmethod
	def test_create_destination_token(cls):
		git = a.services.Git

		with patch.object(git, 'clone') as clone, patch.object(git, '_run') as run:
			asyncio.run(git.create_remote('owner', 'new', from_owner='base', from_name='old', description='Application description', to_token='scoped-test-token'))

			owner, name, path = clone.call_args.args
			clone.assert_called_once_with('base', 'old', path, token=None)
			run.assert_any_await(['repo', 'create', 'owner/new', '--private', '--description', 'Application description'], executable='gh', token='scoped-test-token')
			run.assert_any_await(['push', '--quiet', '--no-follow-tags', '--', 'https://github.com/owner/new.git', 'HEAD'], path=path, token='scoped-test-token')
			assert run.await_count == 2

	# Verify the token reaches each authenticated operation.
	# ----------------------------------------------------------------------
	@classmethod
	def test_remote_tokens(cls):
		git   = a.services.Git
		token = 'scoped-test-token'

		with patch.object(git, '_run') as gh:
			gh.return_value = '["one",null]'
			asyncio.run(git.list_remotes('owner', token=token))
			assert gh.call_args.kwargs['token'] == token

			gh.return_value = subprocess.CompletedProcess([], 0, '', '')
			asyncio.run(git.exists_remote('owner', 'repo', token=token))
			assert gh.call_args.kwargs['token'] == token

			asyncio.run(git.create_remote('owner', 'repo', to_token=token))
			assert gh.call_args.kwargs['token'] == token

			asyncio.run(git.rename_remote('owner', 'repo', 'new', token=token))
			assert gh.call_args.kwargs['token'] == token

		with patch('asyncio.create_subprocess_exec') as run:
			run.return_value.returncode = 0
			run.return_value.communicate.return_value = (b'', b'')

			asyncio.run(git.clone('owner', 'repo', '/checkout', token=token))
			assert run.call_args.kwargs['env']['GH_TOKEN'] == token

	# Supply a credential only to pull's network command, in either mode.
	# ----------------------------------------------------------------------
	@classmethod
	def test_pull_token(cls):
		git   = a.services.Git
		token = 'scoped-test-token'

		with tempfile.TemporaryDirectory() as directory:
			origin   = os.path.join(directory, 'origin')
			checkout = os.path.join(directory, 'checkout')

			subprocess.run(['git', 'init', '-q', '-b', 'master', origin], check=True)
			cls._git(origin, 'config', 'user.name', 'Test')
			cls._git(origin, 'config', 'user.email', 'test@example.org')
			cls._git(origin, 'commit', '-qm', 'Initial', '--allow-empty')
			subprocess.run(['git', 'clone', '-q', origin, checkout], check=True)

			with patch.object(git, '_run', wraps=git._run) as run:
				for exact in (False, True):
					asyncio.run(git.pull(checkout, exact=exact, token=token))
					network, = [call for call in run.await_args_list if call.kwargs.get('token') == token]
					assert network.kwargs['token'] == token
					run.reset_mock()

	# Retain native exceptions while exposing captured diagnostics in tracebacks.
	# ----------------------------------------------------------------------
	@classmethod
	def test_failure_diagnostics(cls):
		git = a.services.Git

		try:
			asyncio.run(git._run(['-c', 'import sys; print("rejected", file=sys.stderr); sys.exit(1)'], executable=sys.executable))
		except subprocess.CalledProcessError as error:
			assert error.returncode == 1
			assert 'rejected' in error.__notes__
		else:
			assert False, 'The command must fail'

	# Read all repository names from the authenticated paginated GitHub query.
	# ----------------------------------------------------------------------
	@classmethod
	def test_list_remotes(cls):
		git = a.services.Git

		with patch.object(git, '_run') as gh:
			gh.return_value = '["one","Weather"]\n["two",null]\n'
			assert asyncio.run(git.list_remotes('owner')) == {'one': 'Weather', 'two': None}

			arguments = gh.call_args.args[0]
			assert arguments[:5] == ['api', 'graphql', '--hostname', git._HOST, '--paginate']
			assert 'owner=owner' in arguments
			assert 'pageInfo { hasNextPage endCursor }' in arguments[6]
			assert 'nodes { name description }' in arguments[6]

			gh.reset_mock()

			for owner in ('', None, 42, 'owner/repo', '-owner', 'owner name'):
				try:
					asyncio.run(git.list_remotes(owner))
				except ValueError:
					gh.assert_not_called()
				else:
					raise AssertionError('Only a valid owner is accepted')

			gh.side_effect = subprocess.CalledProcessError(1, ['gh'])

			try:
				asyncio.run(git.list_remotes('owner'))
			except subprocess.CalledProcessError:
				assert gh.called
			else:
				assert False, 'Discovery errors must propagate'

	# Distinguish a missing repository from authentication and network errors.
	# ----------------------------------------------------------------------
	@classmethod
	def test_exists_remote(cls):
		git = a.services.Git

		with patch.object(git, '_run') as gh:
			gh.return_value = subprocess.CompletedProcess([], 0, 'HTTP/2 200 OK', '')
			assert asyncio.run(git.exists_remote('owner', 'repo')) is True

			gh.return_value = subprocess.CompletedProcess([], 1, 'HTTP/2 404 Not Found', 'gh: Not Found')
			assert asyncio.run(git.exists_remote('owner', 'repo')) is False

			gh.return_value = subprocess.CompletedProcess([], 1, 'HTTP/2 403 Forbidden', 'gh: Forbidden')

			try:
				asyncio.run(git.exists_remote('owner', 'repo'))
			except RuntimeError as error:
				assert 'Forbidden' in str(error)
			else:
				assert False, 'A permission error must not report a missing repository'

			gh.return_value = subprocess.CompletedProcess([], 1, '', 'network unavailable')

			try:
				asyncio.run(git.exists_remote('owner', 'repo'))
			except RuntimeError as error:
				assert 'network unavailable' in str(error)
			else:
				assert False, 'A network error must not report a missing repository'

	# Create with the requested visibility and explicit owner.
	# ----------------------------------------------------------------------
	@classmethod
	def test_create_empty(cls):
		git = a.services.Git

		with patch.object(git, '_run') as gh:
			assert asyncio.run(git.create_remote('owner', 'repo')) is None
			gh.assert_called_once_with(['repo', 'create', 'owner/repo', '--private'], executable='gh', token=None)

		with patch.object(git, '_run') as gh:
			asyncio.run(git.create_remote('owner', 'repo', private=False))
			gh.assert_called_once_with(['repo', 'create', 'owner/repo', '--public'], executable='gh', token=None)

		with patch.object(git, '_run') as gh:
			asyncio.run(git.create_remote('owner', 'repo', description='An application with spaces'))
			gh.assert_called_once_with(['repo', 'create', 'owner/repo', '--private', '--description', 'An application with spaces'], executable='gh', token=None)

	# Seed from an ordinary repository, without requiring GitHub template flags.
	# ----------------------------------------------------------------------
	@classmethod
	def test_create_from_repository(cls):
		git = a.services.Git

		with patch.object(git, 'clone') as clone, patch.object(git, '_run') as run:
			assert asyncio.run(git.create_remote('owner', 'new', from_owner='base', from_name='old')) is None

			owner, name, path = clone.call_args.args
			assert (owner, name) == ('base', 'old')
			run.assert_any_await(['repo', 'create', 'owner/new', '--private'], executable='gh', token=None)
			run.assert_any_await(['push', '--quiet', '--no-follow-tags', '--', 'https://github.com/owner/new.git', 'HEAD'], path=path, token=None)
			assert run.await_count == 2

	# Delete only the explicit remote and propagate provider failures.
	# ----------------------------------------------------------------------
	@classmethod
	def test_delete_remote(cls):
		git = a.services.Git

		with patch.object(git, '_run') as gh:
			assert asyncio.run(git.delete_remote('owner', 'repo')) is None
			gh.assert_called_once_with(['api', '--hostname', git._HOST, '--method', 'DELETE', 'repos/owner/repo'], executable='gh', token=None)
			gh.reset_mock()

			for owner, name in (('', 'repo'), (None, 'repo'), ('owner', None), ('owner', '.'), ('owner', '..'), ('owner', 'repo/extra'), ('https://github.com/owner', 'repo')):
				try:
					asyncio.run(git.delete_remote(owner, name))
				except ValueError:
					gh.assert_not_called()
				else:
					assert False, 'Invalid repository was accepted'

			gh.side_effect = subprocess.CalledProcessError(1, ['gh'])

			try:
				asyncio.run(git.delete_remote('owner', 'repo'))
			except subprocess.CalledProcessError:
				gh.assert_called_once()
			else:
				assert False, 'Deletion failure must propagate'

	# Rename within the current owner without creating or deleting a repository.
	# ----------------------------------------------------------------------
	@classmethod
	def test_rename_remote(cls):
		git = a.services.Git

		with patch.object(git, '_run') as gh:
			assert asyncio.run(git.rename_remote('owner', 'old', 'new.name')) is None
			gh.assert_called_once_with(['api', '--hostname', git._HOST, '--method', 'PATCH', 'repos/owner/old', '-f', 'name=new.name'], executable='gh', token=None)
			gh.reset_mock()

			for owner, name, new_name in (('', 'old', 'new'), ('owner', 'old', 'other/new'), ('owner', 'old', '..'), ('owner', 'old', ''), ('owner', 'old', None)):
				try:
					asyncio.run(git.rename_remote(owner, name, new_name))
				except ValueError:
					gh.assert_not_called()
				else:
					assert False, 'Invalid rename was accepted'

			gh.side_effect = subprocess.CalledProcessError(1, ['gh'])

			try:
				asyncio.run(git.rename_remote('owner', 'old', 'new'))
			except subprocess.CalledProcessError:
				gh.assert_called_once()
			else:
				assert False, 'Rename failure must propagate'

	# Update the tracked remote, not an assumed origin or the working tree.
	# ----------------------------------------------------------------------
	@classmethod
	def test_set_remote(cls):
		git = a.services.Git

		with tempfile.TemporaryDirectory(prefix='almasi_git_url_') as directory:
			origin   = os.path.join(directory, 'origin')
			checkout = os.path.join(directory, 'checkout')

			subprocess.run(['git', 'init', '-q', '-b', 'master', origin], check=True)
			cls._git(origin, 'config', 'user.name', 'Test')
			cls._git(origin, 'config', 'user.email', 'test@example.org')
			cls._git(origin, 'commit', '-qm', 'Initial', '--allow-empty')
			subprocess.run(['git', 'clone', '-q', origin, checkout], check=True)

			cls._git(checkout, 'remote', 'rename', 'origin', 'upstream')
			cls._git(checkout, 'remote', 'add', 'origin', 'https://github.com/owner/unrelated.git')
			cls._git(checkout, 'remote', 'set-url', '--push', 'upstream', 'https://github.com/owner/publish.git')

			commit = cls._git(checkout, 'rev-parse', 'HEAD')
			branch = cls._git(checkout, 'rev-parse', '--abbrev-ref', '@{upstream}')
			for url in ('https://github.com/owner/old.git', 'https://github.com/owner/old', 'git@github.com:owner/old.git', 'ssh://git@github.com/owner/old.git'):
				cls._git(checkout, 'remote', 'set-url', 'upstream', url)
				assert asyncio.run(git.get_remote(checkout)) == ('owner', 'old')

			assert asyncio.run(git.set_remote(checkout, 'owner', 'renamed')) is None
			assert asyncio.run(git.get_remote(checkout)) == ('owner', 'renamed')
			assert cls._git(checkout, 'remote', 'get-url', 'upstream') == 'https://github.com/owner/renamed.git'
			assert cls._git(checkout, 'remote', 'get-url', 'origin') == 'https://github.com/owner/unrelated.git'
			assert cls._git(checkout, 'remote', 'get-url', '--push', 'upstream') == 'https://github.com/owner/publish.git'
			assert cls._git(checkout, 'rev-parse', 'HEAD') == commit
			assert cls._git(checkout, 'rev-parse', '--abbrev-ref', '@{upstream}') == branch

			for url in (origin, 'https://example.org/owner/repo.git', 'https://github.com/owner/repo/extra'):
				cls._git(checkout, 'remote', 'set-url', 'upstream', url)

				try:
					asyncio.run(git.get_remote(checkout))
				except ValueError:
					assert cls._git(checkout, 'remote', 'get-url', 'upstream') == url
				else:
					assert False, 'A non-GitHub upstream was accepted'

			asyncio.run(git.set_remote(checkout, 'owner', 'renamed'))

			try:
				asyncio.run(git.set_remote(directory, 'owner', 'renamed'))
			except ValueError:
				assert asyncio.run(git.get_remote(checkout)) == ('owner', 'renamed')
			else:
				assert False, 'An exact checkout root is required'

	# Copy a native Git tree into a fresh root without its original commits or tags.
	# ----------------------------------------------------------------------
	@classmethod
	def test_create_without_history(cls):
		git = a.services.Git

		with tempfile.TemporaryDirectory() as directory:
			source      = os.path.join(directory, 'source')
			destination = os.path.join(directory, 'destination')
			gh          = os.path.join(directory, 'gh')

			subprocess.run(['git', 'init', '--quiet', '--initial-branch=main', source], check=True)
			subprocess.run(['git', 'init', '--quiet', '--bare', '--initial-branch=main', destination], check=True)

			with open(gh, 'w') as stream:
				stream.write('#!/bin/sh\n[ "$1" = repo ] && [ "$2" = create ] && [ "$GH_TOKEN" = destination-token ]\n')

			os.chmod(gh, 0o755)

			with patch.dict(os.environ, {
				'PATH'                : directory + os.pathsep + os.environ['PATH'],
				'GIT_AUTHOR_NAME'     : 'Test',
				'GIT_AUTHOR_EMAIL'    : 'test@example.org',
				'GIT_COMMITTER_NAME'  : 'Test',
				'GIT_COMMITTER_EMAIL' : 'test@example.org'
			}):
				cls._git(source, 'config', 'commit.gpgSign', 'false')

				with open(os.path.join(source, 'old.txt'), 'w') as stream:
					stream.write('historical content')

				asyncio.run(git.commit(source, 'Old'))
				old = cls._git(source, 'rev-parse', 'HEAD')
				os.remove(os.path.join(source, 'old.txt'))

				filename = os.path.join(source, 'run.sh')
				with open(filename, 'w') as stream:
					stream.write('#!/bin/sh\nexit 0\n')

				os.chmod(filename, 0o755)
				os.symlink('run.sh', os.path.join(source, 'link'))
				asyncio.run(git.commit(source, 'Current'))
				head = cls._git(source, 'rev-parse', 'HEAD')
				tree = cls._git(source, 'rev-parse', 'HEAD^{tree}')
				cls._git(source, 'tag', '-a', 'source-tag', '-m', 'Source')

				with patch.object(git, '_to_url', side_effect=[source, destination]), patch.object(git, 'clone', wraps=git.clone) as clone:
					asyncio.run(git.create_remote(
						'owner', 'new',
						from_owner = 'base',
						from_name  = 'old',
						history    = False,
						from_token = 'source-token',
						to_token   = 'destination-token'
					))
					assert clone.call_args.kwargs == {'token': 'source-token'}

				assert cls._git(destination, 'rev-parse', 'HEAD^{tree}') == tree
				assert cls._git(destination, 'rev-list', '--count', 'HEAD') == '1'
				assert not cls._git(destination, 'tag', '--list')

				for commit in (old, head):
					probe = subprocess.run(['git', '-C', destination, 'cat-file', '-e', commit], capture_output=True)
					assert probe.returncode != 0

				assert cls._git(source, 'rev-parse', 'HEAD') == head
				assert cls._git(source, 'rev-list', '--count', 'HEAD') == '2'

	# Reject incomplete source identities before creating a repository.
	# ----------------------------------------------------------------------
	@classmethod
	def test_create_requires_source_coordinates(cls):
		git = a.services.Git

		with patch.object(git, '_run') as gh, patch.object(git, 'clone') as clone:
			for owner, name in (('base', None), (None, 'old')):
				try:
					asyncio.run(git.create_remote('owner', 'new', from_owner=owner, from_name=name))
				except ValueError:
					gh.assert_not_called()
					clone.assert_not_called()
				else:
					assert False, 'Both source coordinates are required'

	# Derive the clone address internally from the two remote coordinates.
	# ----------------------------------------------------------------------
	@classmethod
	def test_clone_coordinates(cls):
		git = a.services.Git

		with patch.object(git, '_run') as run:
			assert asyncio.run(git.clone('owner', 'repo.name', '/checkout', timeout=5)) == '/checkout'
			run.assert_called_once_with(['clone', '--quiet', '--', 'https://github.com/owner/repo.name.git', '/checkout'], timeout=5, token=None)

	# Reject ambiguous names before invoking the CLI.
	# ----------------------------------------------------------------------
	@classmethod
	def test_invalid_repository(cls):
		git = a.services.Git

		with patch.object(git, '_run') as gh:
			try:
				asyncio.run(git.exists_remote('', 'repo'))
			except ValueError:
				assert not gh.called
			else:
				assert False, 'An explicit owner is required'

	# Pull forward and backward without keeping any deployment history.
	# ----------------------------------------------------------------------
	@classmethod
	def test_pull_matches_remote_head(cls):
		with tempfile.TemporaryDirectory() as folder:
			remote = os.path.join(folder, 'remote.git')
			writer = os.path.join(folder, 'writer')
			local  = os.path.join(folder, 'local')
			os.mkdir(writer)
			cls._git(writer, 'init', '-q', '-b', 'master')
			cls._git(writer, 'config', 'user.name', 'Test')
			cls._git(writer, 'config', 'user.email', 'test@example.org')
			file = os.path.join(writer, 'app.py')

			with open(file, 'w', encoding='utf-8') as stream:
				stream.write('version = 1\n')

			cls._git(writer, 'add', '.')
			cls._git(writer, 'commit', '-qm', 'A')
			first = cls._git(writer, 'rev-parse', 'HEAD')
			subprocess.run(['git', 'init', '-q', '--bare', remote], check=True)
			cls._git(writer, 'remote', 'add', 'origin', remote)
			cls._git(writer, 'push', '-q', '-u', 'origin', 'master')
			subprocess.run(['git', 'clone', '-q', '-b', 'master', remote, local], check=True)

			service = a.services.Git

			with open(file, 'w', encoding='utf-8') as stream:
				stream.write('version = 2\n')

			cls._git(writer, 'commit', '-qam', 'B')
			b = cls._git(writer, 'rev-parse', 'HEAD')
			cls._git(writer, 'push', '-q', 'origin', 'master')
			assert asyncio.run(service.pull(local, exact=True)) == b
			assert cls._git(local, 'rev-parse', 'HEAD') == b

			cls._git(writer, 'reset', '--hard', first)
			cls._git(writer, 'push', '-q', '--force', 'origin', 'master')
			assert asyncio.run(service.pull(local, exact=True)) == first
			assert cls._git(local, 'rev-parse', 'HEAD') == first

			with open(os.path.join(local, 'app.py'), 'a', encoding='utf-8') as stream:
				stream.write('# Uncommitted\n')

			try:
				asyncio.run(service.pull(local, exact=True))
			except RuntimeError as error:
				assert 'Uncommitted' in str(error)
			else:
				raise AssertionError('Dirty tracked files were overwritten')

	# Commit additions, updates, deletions and renames, then publish the actual SHA.
	# ----------------------------------------------------------------------
	@classmethod
	def test_commit_push(cls):
		git = a.services.Git

		with tempfile.TemporaryDirectory(prefix='almasi_git_publish_') as directory:
			remote   = os.path.join(directory, 'remote.git')
			checkout = os.path.join(directory, 'checkout')
			reader   = os.path.join(directory, 'reader')
			subprocess.run(['git', 'init', '--quiet', '--bare', '-b', 'master', remote], check=True)

			with patch.object(git, '_to_url', return_value=remote):
				asyncio.run(git.clone('owner', 'repo', checkout))

			cls._git(checkout, 'config', 'user.name', 'Test')
			cls._git(checkout, 'config', 'user.email', 'test@example.org')
			cls._git(checkout, 'config', 'commit.gpgSign', 'false')

			for name in ('keep.py', 'delete.py', 'rename.py'):
				with open(os.path.join(checkout, name), 'w', encoding='utf-8') as stream:
					stream.write('value = 1\n')

			first = asyncio.run(git.commit(checkout, 'Initial'))
			assert first == cls._git(checkout, 'rev-parse', 'HEAD')
			assert asyncio.run(git.push(checkout)) == first
			assert cls._git(remote, 'rev-parse', 'refs/heads/master') == first
			assert cls._git(checkout, 'rev-parse', '--abbrev-ref', '@{upstream}') == 'origin/master'
			subprocess.run(['git', 'clone', '--quiet', remote, reader], check=True)

			with open(os.path.join(checkout, 'keep.py'), 'w', encoding='utf-8') as stream:
				stream.write('value = 2\n')

			with open(os.path.join(checkout, 'new.py'), 'w', encoding='utf-8') as stream:
				stream.write('value = 3\n')

			os.remove(os.path.join(checkout, 'delete.py'))
			os.rename(os.path.join(checkout, 'rename.py'), os.path.join(checkout, 'renamed.py'))

			second = asyncio.run(git.commit(checkout, 'Update'))
			assert second != first
			assert cls._git(remote, 'rev-parse', 'HEAD') == first
			assert asyncio.run(git.push(checkout)) == second
			assert asyncio.run(git.pull(reader)) == second
			assert set(cls._git(reader, 'ls-files').splitlines()) == {'keep.py', 'new.py', 'renamed.py'}
			assert cls._git(reader, 'show', 'HEAD:keep.py') == 'value = 2'
			assert cls._git(reader, 'show', 'HEAD:new.py') == 'value = 3'
			assert cls._git(reader, 'show', 'HEAD:renamed.py') == 'value = 1'

			try:
				asyncio.run(git.commit(checkout, 'No changes'))
			except subprocess.CalledProcessError:
				assert cls._git(checkout, 'rev-parse', 'HEAD') == second
			else:
				raise AssertionError('Unexpected empty commit')

			# Refuse a divergent remote update without overwriting either history.
			# ----------------------------------------------------------------------
			cls._git(reader, 'config', 'user.name', 'Test')
			cls._git(reader, 'config', 'user.email', 'test@example.org')
			cls._git(reader, 'config', 'commit.gpgSign', 'false')

			for path, value in ((reader, '4'), (checkout, '5')):
				with open(os.path.join(path, 'keep.py'), 'w', encoding='utf-8') as stream:
					stream.write(f'value = {value}\n')

			remote_head = asyncio.run(git.commit(reader, 'Remote update'))
			local_head  = asyncio.run(git.commit(checkout, 'Local update'))
			assert asyncio.run(git.push(reader)) == remote_head

			try:
				asyncio.run(git.push(checkout))
			except subprocess.CalledProcessError:
				assert cls._git(remote, 'rev-parse', 'HEAD') == remote_head
				assert cls._git(checkout, 'rev-parse', 'HEAD') == local_head
			else:
				raise AssertionError('Divergent push must not force an update')

	# Establish a new branch and honor a differently named configured upstream.
	# ----------------------------------------------------------------------
	@classmethod
	def test_push_upstream(cls):
		git = a.services.Git

		with tempfile.TemporaryDirectory() as directory:
			remote   = os.path.join(directory, 'remote.git')
			checkout = os.path.join(directory, 'checkout')
			subprocess.run(['git', 'init', '--quiet', '--bare', '-b', 'master', remote], check=True)
			subprocess.run(['git', 'init', '--quiet', '-b', 'local', checkout], check=True)
			cls._git(checkout, 'config', 'user.name', 'Test')
			cls._git(checkout, 'config', 'user.email', 'test@example.org')
			cls._git(checkout, 'config', 'commit.gpgSign', 'false')
			cls._git(checkout, 'remote', 'add', 'publish', remote)

			with open(os.path.join(checkout, 'file.py'), 'w', encoding='utf-8') as stream:
				stream.write('value = 1\n')

			first = asyncio.run(git.commit(checkout, 'First'))
			cls._git(checkout, 'tag', 'local')
			assert asyncio.run(git.push(checkout)) == first
			assert cls._git(checkout, 'rev-parse', '--abbrev-ref', '@{upstream}') == 'publish/local'
			assert cls._git(remote, 'for-each-ref', '--format=%(refname)', 'refs/heads') == 'refs/heads/local'
			cls._git(checkout, 'remote', 'add', 'unrelated', remote)
			cls._git(checkout, 'config', 'branch.local.merge', 'refs/heads/other')
			assert asyncio.run(git.push(checkout)) == first
			assert cls._git(remote, 'rev-parse', 'refs/heads/other') == first
			assert cls._git(checkout, 'rev-parse', '--abbrev-ref', '@{upstream}') == 'publish/other'
			assert cls._git(remote, 'for-each-ref', '--format=%(refname)', 'refs/heads') == 'refs/heads/local\nrefs/heads/other'

			with patch.object(git, '_run', wraps=git._run) as run:
				assert asyncio.run(git.push(checkout, timeout=5, token='scoped-test-token')) == first
				network, = [call for call in run.await_args_list if call.kwargs.get('token') == 'scoped-test-token']
				assert network.kwargs == {'path': os.path.realpath(checkout), 'timeout': 5, 'token': 'scoped-test-token'}
				assert network.args[0][-2:] == ['publish', 'HEAD:refs/heads/other']

			cls._git(checkout, 'checkout', '-qb', 'ambiguous')

			try:
				asyncio.run(git.push(checkout))
			except ValueError:
				assert cls._git(remote, 'for-each-ref', '--format=%(refname)', 'refs/heads/ambiguous') == ''
			else:
				raise AssertionError('Ambiguous first push was accepted')

			for path in (directory, remote):
				try:
					asyncio.run(git.commit(path, 'Invalid checkout'))
				except ValueError:
					assert not asyncio.run(git.is_cloned(path))
				else:
					raise AssertionError('Commit requires an exact working checkout')

				try:
					asyncio.run(git.push(path))
				except ValueError:
					assert not asyncio.run(git.is_cloned(path))
				else:
					raise AssertionError('Push requires an exact working checkout')

