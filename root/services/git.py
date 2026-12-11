# ==============================================================================
# GIT SERVICE
# ==============================================================================
# PURPOSE:
# Provide local Git and remote GitHub operations to Almasi libraries.
#
# RESPONSIBILITY BOUNDARIES:
# Owns: Local checkout and remote GitHub repository operations.
# Delegates: Git execution and authentication to Git and GitHub CLI.
# ==============================================================================

import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
from weakref import WeakValueDictionary

from almasi import a


class Git(a.Singleton):

	_HOST           = 'github.com'          # GitHub host for remote operations.
	_checkout_locks = WeakValueDictionary()  # Serialize async network updates per checkout.

	# ======================================================================
	# PRIVATE METHODS
	# ======================================================================

	# Share noninteractive, hook-free configuration across all CLI operations.
	# ----------------------------------------------------------------------
	def _environment(self, token=None):
		environment = dict(
			os.environ,
			GH_HOST             = self._HOST,
			GH_PROMPT_DISABLED  = '1',
			GIT_TERMINAL_PROMPT = '0'
		)

		settings = [('core.hooksPath', os.devnull)]

		if token is not None:
			if isinstance(token, str) and token and not any(character.isspace() for character in token):
				environment['GH_TOKEN'] = token
				credential              = f'credential.https://{self._HOST}.helper'
				settings.extend([(credential, ''), (credential, '!gh auth git-credential')])
			else:
				raise ValueError('Expected a nonempty GitHub token without whitespace')

		index = int(environment.get('GIT_CONFIG_COUNT', '0'))

		for key, value in settings:
			environment[f'GIT_CONFIG_KEY_{index}']   = key
			environment[f'GIT_CONFIG_VALUE_{index}'] = value
			index += 1

		environment['GIT_CONFIG_COUNT'] = str(index)

		return environment

	# Execute Git commands with native results and cancellation of the subprocess.
	# ----------------------------------------------------------------------
	async def _run(
		self,
		arguments,
		timeout = None,
		check   = True,
		token   = None
	):
		process = await asyncio.create_subprocess_exec(
			*arguments,
			env    = self._environment(token),
			stdout = asyncio.subprocess.PIPE,
			stderr = asyncio.subprocess.PIPE
		)

		try:
			stdout, stderr = await asyncio.wait_for(process.communicate(), timeout)
		except (asyncio.CancelledError, asyncio.TimeoutError):
			if process.returncode is None:
				process.kill()

			await process.communicate()
			raise

		result = subprocess.CompletedProcess(
			arguments,
			process.returncode,
			stdout.decode('utf-8', errors='replace'),
			stderr.decode('utf-8', errors='replace')
		)

		if check and result.returncode:
			try:
				result.check_returncode()
			except subprocess.CalledProcessError as error:
				for output in (error.stdout, error.stderr):
					if output and output.strip():
						error.add_note(output.strip())

				raise

		return result

	# Require the selected working tree itself, never a containing repository.
	# ----------------------------------------------------------------------
	async def _checkout(self, path):
		path = os.path.realpath(path)

		if await self.is_cloned(path):
			result = ['git', '-C', path, '--git-dir=.git', '--work-tree=.']
		else:
			raise ValueError(f'Expected a Git working checkout root: {path}')

		return result

	# Resolve the configured upstream and its remote on each operation.
	# ----------------------------------------------------------------------
	async def _upstream(self, command):
		upstream = (await self._run([*command, 'rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{upstream}'])).stdout.strip()
		branch   = (await self._run([*command, 'symbolic-ref', 'HEAD'])).stdout.strip().removeprefix('refs/heads/')
		remote   = (await self._run([*command, 'config', '--get', f'branch.{branch}.remote'])).stdout.strip()

		return upstream, remote

	# Serialize concurrent pulls and pushes of one working tree, not unrelated trees.
	# ----------------------------------------------------------------------
	def _checkout_lock(self, path):
		lock = self._checkout_locks.get(path)

		if lock is None:
			lock = asyncio.Lock()
			self._checkout_locks[path] = lock

		return lock

	# Validate the two coordinates before forming a GitHub repository slug.
	# ----------------------------------------------------------------------
	def _get_slug(self, owner, name):
		is_valid = (
			isinstance(owner, str)
			and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*', owner)
			and isinstance(name, str)
			and re.fullmatch(r'[A-Za-z0-9_.-]+', name)
			and name not in ('.', '..')
		)

		if is_valid:
			result = f'{owner}/{name}'
		else:
			raise ValueError(f'Expected GitHub owner and name: {owner!r}, {name!r}')

		return result

	# Derive the canonical HTTPS address from repository identity.
	# ----------------------------------------------------------------------
	def _to_url(self, owner, name):
		return f'https://{self._HOST}/{self._get_slug(owner, name)}.git'

	# Recover repository coordinates from supported GitHub remote addresses.
	# ----------------------------------------------------------------------
	def _from_url(self, url):
		host  = re.escape(self._HOST)
		match = re.fullmatch(rf'(?:https://{host}/|ssh://git@{host}/|git@{host}:)([^/]+)/([^/]+)', url)

		if match is not None:
			owner, name = match.groups()
			name        = name.removesuffix('.git')
			self._get_slug(owner, name)
		else:
			raise ValueError('Expected a GitHub upstream remote')

		return owner, name

	# Use the authenticated GitHub CLI without interactive prompts.
	# ----------------------------------------------------------------------
	async def _gh(
		self,
		arguments,
		check = True,
		token = None
	):
		return await self._run(['gh', *arguments], check=check, token=token)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Clone an explicitly named GitHub repository into the selected path.
	# ----------------------------------------------------------------------
	async def clone(
		self,
		owner   : str,
		name    : str,
		path    : str,
		timeout : float | None = None,
		*,
		token   : str   | None  = None
	) -> str:
		url = self._to_url(owner, name)
		await self._run(['git', 'clone', '--quiet', '--', url, path], timeout=timeout, token=token)

		return path

	# Check staged, unstaged and untracked changes before replacing a checkout.
	# ----------------------------------------------------------------------
	async def is_clean(
		self,
		path : str  # Exact working checkout root.
	) -> bool:
		command = await self._checkout(path)
		status  = (await self._run([*command, 'status', '--porcelain', '--untracked-files=all'])).stdout.strip()

		return not status

	# Save the working tree and index using the native Git stash stack.
	# ----------------------------------------------------------------------
	async def stash(
		self,
		path : str  # Exact working checkout root.
	) -> str | None:
		result = None

		if not await self.is_clean(path):
			command = await self._checkout(path)
			await self._run([*command, 'stash', 'push', '--include-untracked'])
			result = (await self._run([*command, 'rev-parse', '--verify', 'refs/stash'])).stdout.strip()

		return result

	# Restore and consume the selected native stash, including its index.
	# ----------------------------------------------------------------------
	async def unstash(
		self,
		path   : str,               # Exact working checkout root.
		handle : str | None = None  # Stash commit SHA; None selects the latest.
	) -> None:
		command = await self._checkout(path)
		stashes = (await self._run([*command, 'stash', 'list', '--format=%H'])).stdout.splitlines()

		if stashes:
			if handle is None or handle in stashes:
				index = stashes.index(handle) if handle is not None else 0
				await self._run([*command, 'stash', 'pop', '--index', f'stash@{{{index}}}'])
			else:
				raise LookupError(f'Unknown stash: {handle}')
		else:
			raise LookupError('No stash to restore')

	# Replace a clean local checkout with a fresh clone of the selected remote.
	# ----------------------------------------------------------------------
	async def replace_local(
		self,
		remote     : tuple[str, str],   # GitHub repository owner and name.
		local_path : str,               # Destination checkout path.
		*,
		token      : str | None = None  # Operation-specific credentials.
	) -> str:
		owner, name = remote
		path        = os.path.abspath(os.path.expanduser(local_path))

		self._get_slug(owner, name)

		if os.path.realpath(path) == path:
			if os.path.lexists(path):
				if await self.is_clean(path):
					shutil.rmtree(path)
				else:
					raise RuntimeError(f'Uncommitted changes prevent replacement: {path}')

			result = await self.clone(owner, name, path, token=token)
		else:
			raise ValueError(f'Symbolic link in checkout path: {path}')

		return result

	# Resolve the GitHub identity of the checkout's configured upstream.
	# ----------------------------------------------------------------------
	async def get_remote(
		self,
		path : str  # Exact working checkout root.
	) -> tuple[str, str]:
		command   = await self._checkout(path)
		_, remote = await self._upstream(command)
		url       = (await self._run([*command, 'config', '--get', f'remote.{remote}.url'])).stdout.strip()

		return self._from_url(url)

	# Update the configured upstream without changing branch or checkout contents.
	# ----------------------------------------------------------------------
	async def set_remote(
		self,
		path  : str,  # Exact working checkout root.
		owner : str,  # New repository owner.
		name  : str   # New repository name.
	) -> None:
		url       = self._to_url(owner, name)
		command   = await self._checkout(path)
		_, remote = await self._upstream(command)

		await self._run([*command, 'remote', 'set-url', '--', remote, url])

	# Update one checkout using the requested upstream synchronization policy.
	# ----------------------------------------------------------------------
	async def pull(
		self,
		path    : str,
		*,
		exact   : bool         = False,
		timeout : float | None = None,
		token   : str   | None = None
	) -> str:
		command = await self._checkout(path)

		async with self._checkout_lock(command[2]):
			if exact:
				if not (await self._run([*command, 'status', '--porcelain', '--untracked-files=no'])).stdout.strip():
					upstream, remote = await self._upstream(command)
					await self._run([*command, 'fetch', '--quiet', '--no-tags', remote], timeout=timeout, token=token)

					if not (await self._run([*command, 'status', '--porcelain', '--untracked-files=no'])).stdout.strip():
						commit  = (await self._run([*command, 'rev-parse', '--verify', upstream + '^{commit}'])).stdout.strip()
						current = (await self._run([*command, 'rev-parse', 'HEAD'])).stdout.strip()

						if current != commit:
							await self._run([*command, 'reset', '--hard', '--quiet', commit])
					else:
						raise RuntimeError('Uncommitted tracked files prevent Git synchronization')
				else:
					raise RuntimeError('Uncommitted tracked files prevent Git synchronization')
			else:
				await self._run([*command, 'pull', '--ff-only', '--quiet'], timeout=timeout, token=token)

			result = (await self._run([*command, 'rev-parse', 'HEAD'])).stdout.strip()

		return result

	# Commit the selected checkout's complete non-ignored changes locally.
	# ----------------------------------------------------------------------
	async def commit(
		self,
		path   : str,  # Exact working checkout root.
		message: str   # Commit message.
	) -> str:
		command = await self._checkout(path)

		if isinstance(message, str) and message.strip():
			await self._run([*command, 'add', '--all', '--', '.'])
			await self._run([*command, 'commit', '--quiet', '-m', message])
			result = (await self._run([*command, 'rev-parse', '--verify', 'HEAD'])).stdout.strip()
		else:
			raise ValueError('Expected a nonempty commit message')

		return result

	# Publish the current branch to its upstream, establishing it on first push.
	# ----------------------------------------------------------------------
	async def push(
		self,
		path    : str,                 # Exact working checkout root.
		*,
		timeout : float | None = None,  # Network command timeout in seconds.
		token   : str   | None = None   # Optional operation-scoped HTTPS credential.
	) -> str:
		command = await self._checkout(path)

		async with self._checkout_lock(command[2]):
			branch = (await self._run([*command, 'symbolic-ref', 'HEAD'])).stdout.strip()
			name   = branch.removeprefix('refs/heads/')
			remote, merge = [
				await self._run([*command, 'config', '--get', f'branch.{name}.{key}'], check=False)
				for key in ('remote', 'merge')
			]

			if remote.returncode == merge.returncode == 0:
				target, ref = remote.stdout.strip(), merge.stdout.strip()
			elif remote.returncode == merge.returncode == 1:
				target, = (await self._run([*command, 'remote'])).stdout.splitlines()
				ref = branch
			else:
				raise ValueError('Incomplete or invalid branch upstream configuration')

			if target and ref.startswith('refs/heads/'):
				result = (await self._run([*command, 'rev-parse', '--verify', 'HEAD'])).stdout.strip()
				await self._run([
					*command, 'push', '--quiet', '--no-force', '--no-follow-tags',
					'--set-upstream', '--', target, f'HEAD:{ref}'
				], timeout=timeout, token=token)
			else:
				raise ValueError('Expected a configured remote and upstream branch')

		return result

	# Recognize working checkout roots, including linked Git worktrees.
	# ----------------------------------------------------------------------
	async def is_cloned(
		self,
		path : str  # Candidate working checkout root.
	) -> bool:
		result = False

		if os.path.exists(os.path.join(path, '.git')):
			probe = await self._run(
				['git', '-C', path, '--git-dir=.git', '--work-tree=.', 'rev-parse', '--is-inside-work-tree'],
				check=False
			)
			result = probe.returncode == 0 and probe.stdout.strip() == 'true'

		return result

	# List all repositories visible to the authenticated identity under one owner.
	# ----------------------------------------------------------------------
	async def list_remotes(
		self,
		owner : str,               # GitHub repository owner.
		*,
		token : str | None = None  # Operation-specific credentials.
	) -> dict[str, str | None]:
		if isinstance(owner, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*', owner):
			query = '''query($owner: String!, $endCursor: String) {
				repositoryOwner(login: $owner) {
					repositories(first: 100, after: $endCursor, ownerAffiliations: OWNER) {
						nodes { name description }
						pageInfo { hasNextPage endCursor }
					}
				}
			}'''
			response = await self._gh([
				'api', 'graphql', '--hostname', self._HOST, '--paginate',
				'-f', f'query={query}', '-f', f'owner={owner}',
				'--jq', '.data.repositoryOwner.repositories.nodes[] | [.name, .description] | @json'
			], token=token)
			result = dict(json.loads(line) for line in response.stdout.splitlines())
		else:
			raise ValueError(f'Expected GitHub owner: {owner!r}')

		return result

	# Check repository visibility to the authenticated GitHub identity.
	# ----------------------------------------------------------------------
	async def exists_remote(
		self,
		owner : str,               # Repository owner.
		name  : str,               # Repository name.
		*,
		token : str | None = None  # Operation-specific credentials.
	) -> bool:
		slug  = self._get_slug(owner, name)
		probe = await self._gh(['api', '--hostname', self._HOST, '--include', f'repos/{slug}'], check=False, token=token)

		if probe.returncode == 0:
			result = True
		elif re.match(r'HTTP/\S+ 404\b', probe.stdout):
			result = False
		else:
			raise RuntimeError(f'GitHub lookup failed for {slug}: {probe.stderr.strip()}')

		return result

	# Create an independent repository, optionally with the source branch.
	# ----------------------------------------------------------------------
	async def create_remote(
		self,
		owner       : str,                # Destination repository owner.
		name        : str,                # Destination repository name.
		from_owner  : str | None = None,  # Optional source repository owner.
		from_name   : str | None = None,  # Optional source repository name.
		private     : bool       = True,  # Whether the repository is private.
		*,
		description : str | None = None,  # Optional GitHub repository description.
		token       : str | None = None   # Operation-specific credentials.
	) -> None:
		slug       = self._get_slug(owner, name)
		visibility = '--private' if private else '--public'
		arguments  = ['repo', 'create', slug, visibility]

		if description is not None:
			arguments.extend(['--description', description])

		if from_owner is None and from_name is None:
			await self._gh(arguments, token=token)
		elif from_owner is not None and from_name is not None:
			with tempfile.TemporaryDirectory(prefix='almasi_git_') as path:
				await self.clone(from_owner, from_name, path)
				await self._gh(arguments, token=token)
				await self._run(['git', '-C', path, 'push', '--quiet', '--', self._to_url(owner, name), 'HEAD'], token=token)
		else:
			raise ValueError('Source owner and name must be supplied together')

	# Delete exactly one explicitly named remote repository.
	# ----------------------------------------------------------------------
	async def delete_remote(
		self,
		owner : str,               # Repository owner.
		name  : str,               # Repository name.
		*,
		token : str | None = None  # Operation-specific credentials.
	) -> None:
		slug = self._get_slug(owner, name)
		await self._gh(['api', '--hostname', self._HOST, '--method', 'DELETE', f'repos/{slug}'], token=token)

	# Rename a repository within its existing owner, preserving its history.
	# ----------------------------------------------------------------------
	async def rename_remote(
		self,
		owner    : str,               # Repository owner.
		name     : str,               # Existing repository name.
		new_name : str,               # Replacement repository name.
		*,
		token    : str | None = None  # Operation-specific credentials.
	) -> None:
		slug = self._get_slug(owner, name)
		self._get_slug(owner, new_name)
		await self._gh(['api', '--hostname', self._HOST, '--method', 'PATCH', f'repos/{slug}', '-f', f'name={new_name}'], token=token)
