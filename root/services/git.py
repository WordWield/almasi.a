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

	# Preserve native failures and their captured diagnostics.
	# ----------------------------------------------------------------------
	def _annotate_error(self, error):
		for output in (error.stdout, error.stderr):
			if output and output.strip():
				error.add_note(output.strip())

	# Execute short local and synchronous remote operations without a shell.
	# ----------------------------------------------------------------------
	def _run(
		self,
		arguments,
		timeout = None,
		check   = True,
		token   = None
	):
		try:
			result = subprocess.run(
				arguments,
				env            = self._environment(token),
				capture_output = True,
				text           = True,
				timeout        = timeout,
				check          = check
			)
		except subprocess.CalledProcessError as error:
			self._annotate_error(error)
			raise

		return result

	# Await a Git operation without blocking the caller's event loop.
	# ----------------------------------------------------------------------
	async def _run_async(
		self,
		arguments,
		timeout = None,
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

		if process.returncode == 0:
			result = stdout.decode('utf-8', errors='replace').strip()
		else:
			error = subprocess.CalledProcessError(
				process.returncode, arguments,
				output = stdout.decode('utf-8', errors='replace'),
				stderr = stderr.decode('utf-8', errors='replace')
			)
			self._annotate_error(error)
			raise error

		return result

	# Require the selected working tree itself, never a containing repository.
	# ----------------------------------------------------------------------
	def _checkout(self, path):
		path = os.path.realpath(path)

		if self.is_cloned(path):
			result = ['git', '-C', path, '--git-dir=.git', '--work-tree=.']
		else:
			raise ValueError(f'Expected a Git working checkout root: {path}')

		return result

	# Resolve the configured upstream and its remote on each operation.
	# ----------------------------------------------------------------------
	def _upstream(self, command):
		upstream = self._run([*command, 'rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{upstream}']).stdout.strip()
		branch   = self._run([*command, 'symbolic-ref', 'HEAD']).stdout.strip().removeprefix('refs/heads/')
		remote   = self._run([*command, 'config', '--get', f'branch.{branch}.remote']).stdout.strip()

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
	def _gh(
		self,
		arguments,
		check = True,
		token = None
	):
		return self._run(['gh', *arguments], check=check, token=token)

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Clone an explicitly named GitHub repository into the selected path.
	# ----------------------------------------------------------------------
	def clone(
		self,
		owner   : str,
		name    : str,
		path    : str,
		timeout : float | None = None,
		*,
		token   : str   | None  = None
	) -> str:
		url = self._to_url(owner, name)
		self._run(['git', 'clone', '--quiet', '--', url, path], timeout=timeout, token=token)

		return path

	# Check staged, unstaged and untracked changes before replacing a checkout.
	# ----------------------------------------------------------------------
	async def is_clean(
		self,
		path : str  # Exact working checkout root.
	) -> bool:
		command = self._checkout(path)
		status  = await self._run_async([*command, 'status', '--porcelain', '--untracked-files=all'])

		return not status

	# Save the working tree and index using the native Git stash stack.
	# ----------------------------------------------------------------------
	async def stash(
		self,
		path : str  # Exact working checkout root.
	) -> str | None:
		result = None

		if not await self.is_clean(path):
			command = self._checkout(path)
			await self._run_async([*command, 'stash', 'push', '--include-untracked'])
			result = await self._run_async([*command, 'rev-parse', '--verify', 'refs/stash'])

		return result

	# Restore and consume the selected native stash, including its index.
	# ----------------------------------------------------------------------
	async def unstash(
		self,
		path   : str,               # Exact working checkout root.
		handle : str | None = None  # Stash commit SHA; None selects the latest.
	) -> None:
		command = self._checkout(path)
		stashes = (await self._run_async([*command, 'stash', 'list', '--format=%H'])).splitlines()

		if stashes:
			if handle is None or handle in stashes:
				index = stashes.index(handle) if handle is not None else 0
				await self._run_async([*command, 'stash', 'pop', '--index', f'stash@{{{index}}}'])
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

			result = self.clone(owner, name, path, token=token)
		else:
			raise ValueError(f'Symbolic link in checkout path: {path}')

		return result

	# Resolve the GitHub identity of the checkout's configured upstream.
	# ----------------------------------------------------------------------
	def get_remote(self, path: str) -> tuple[str, str]:
		'''Return (owner, name) for a configured GitHub HTTPS or SSH upstream.'''
		command   = self._checkout(path)
		_, remote = self._upstream(command)
		url       = self._run([*command, 'config', '--get', f'remote.{remote}.url']).stdout.strip()

		return self._from_url(url)

	# Update the configured upstream without changing branch or checkout contents.
	# ----------------------------------------------------------------------
	def set_remote(self, path: str, owner: str, name: str) -> None:
		'''Set the upstream fetch URL to the selected GitHub repository.
		An explicitly configured push URL is not changed.'''
		url       = self._to_url(owner, name)
		command   = self._checkout(path)
		_, remote = self._upstream(command)

		self._run([*command, 'remote', 'set-url', '--', remote, url])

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
		'''Fetch and update the selected checkout, returning its final HEAD.
		By default allow only fast-forward updates. exact=True matches upstream
		HEAD, including rewinds, and rejects uncommitted tracked changes.
		Timeout is in seconds per network command; cancellation stops that
		command. Use exact mode only for dedicated deployment checkouts.'''
		command = self._checkout(path)

		async with self._checkout_lock(command[2]):
			if exact:
				if not self._run([*command, 'status', '--porcelain', '--untracked-files=no']).stdout.strip():
					upstream, remote = self._upstream(command)
					await self._run_async([*command, 'fetch', '--quiet', '--no-tags', remote], timeout=timeout, token=token)

					if not self._run([*command, 'status', '--porcelain', '--untracked-files=no']).stdout.strip():
						commit  = self._run([*command, 'rev-parse', '--verify', upstream + '^{commit}']).stdout.strip()
						current = self._run([*command, 'rev-parse', 'HEAD']).stdout.strip()

						if current != commit:
							self._run([*command, 'reset', '--hard', '--quiet', commit])
					else:
						raise RuntimeError('Uncommitted tracked files prevent Git synchronization')
				else:
					raise RuntimeError('Uncommitted tracked files prevent Git synchronization')
			else:
				await self._run_async([*command, 'pull', '--ff-only', '--quiet'], timeout=timeout, token=token)

			result = self._run([*command, 'rev-parse', 'HEAD']).stdout.strip()

		return result

	# Commit the selected checkout's complete non-ignored changes locally.
	# ----------------------------------------------------------------------
	def commit(
		self,
		path   : str,  # Exact working checkout root.
		message: str   # Commit message.
	) -> str:
		command = self._checkout(path)

		if isinstance(message, str) and message.strip():
			self._run([*command, 'add', '--all', '--', '.'])
			self._run([*command, 'commit', '--quiet', '-m', message])
			result = self._run([*command, 'rev-parse', '--verify', 'HEAD']).stdout.strip()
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
		command = self._checkout(path)

		async with self._checkout_lock(command[2]):
			branch = self._run([*command, 'symbolic-ref', 'HEAD']).stdout.strip()
			name   = branch.removeprefix('refs/heads/')
			remote, merge = (self._run([*command, 'config', '--get', f'branch.{name}.{key}'], check=False)
				for key in ('remote', 'merge'))

			if remote.returncode == merge.returncode == 0:
				target, ref = remote.stdout.strip(), merge.stdout.strip()
			elif remote.returncode == merge.returncode == 1:
				target, = self._run([*command, 'remote']).stdout.splitlines()
				ref = branch
			else:
				raise ValueError('Incomplete or invalid branch upstream configuration')

			if target and ref.startswith('refs/heads/'):
				result = self._run([*command, 'rev-parse', '--verify', 'HEAD']).stdout.strip()
				await self._run_async([
					*command, 'push', '--quiet', '--no-force', '--no-follow-tags',
					'--set-upstream', '--', target, f'HEAD:{ref}'
				], timeout=timeout, token=token)
			else:
				raise ValueError('Expected a configured remote and upstream branch')

		return result

	# Recognize working checkout roots, including linked Git worktrees.
	# ----------------------------------------------------------------------
	def is_cloned(self, path: str) -> bool:
		result = False

		if os.path.exists(os.path.join(path, '.git')):
			probe = self._run(
				['git', '-C', path, '--git-dir=.git', '--work-tree=.', 'rev-parse', '--is-inside-work-tree'],
				check=False
			)
			result = probe.returncode == 0 and probe.stdout.strip() == 'true'

		return result

	# List all repositories visible to the authenticated identity under one owner.
	# ----------------------------------------------------------------------
	def list_remotes(self, owner: str, *, token: str | None = None) -> dict[str, str | None]:
		if isinstance(owner, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*', owner):
			query = '''query($owner: String!, $endCursor: String) {
				repositoryOwner(login: $owner) {
					repositories(first: 100, after: $endCursor, ownerAffiliations: OWNER) {
						nodes { name description }
						pageInfo { hasNextPage endCursor }
					}
				}
			}'''
			response = self._gh([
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
	def exists_remote(self, owner: str, name: str, *, token: str | None = None) -> bool:
		slug  = self._get_slug(owner, name)
		probe = self._gh(['api', '--hostname', self._HOST, '--include', f'repos/{slug}'], check=False, token=token)

		if probe.returncode == 0:
			result = True
		elif re.match(r'HTTP/\S+ 404\b', probe.stdout):
			result = False
		else:
			raise RuntimeError(f'GitHub lookup failed for {slug}: {probe.stderr.strip()}')

		return result

	# Create an independent repository, optionally with the source branch.
	# ----------------------------------------------------------------------
	def create_remote(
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
			self._gh(arguments, token=token)
		elif from_owner is not None and from_name is not None:
			with tempfile.TemporaryDirectory(prefix='almasi_git_') as path:
				self.clone(from_owner, from_name, path)
				self._gh(arguments, token=token)
				self._run(['git', '-C', path, 'push', '--quiet', '--', self._to_url(owner, name), 'HEAD'], token=token)
		else:
			raise ValueError('Source owner and name must be supplied together')

	# Delete exactly one explicitly named remote repository.
	# ----------------------------------------------------------------------
	def delete_remote(self, owner: str, name: str, *, token: str | None = None) -> None:
		'''Permanently delete the selected GitHub repository.'''
		slug = self._get_slug(owner, name)
		self._gh(['api', '--hostname', self._HOST, '--method', 'DELETE', f'repos/{slug}'], token=token)

	# Rename a repository within its existing owner, preserving its history.
	# ----------------------------------------------------------------------
	def rename_remote(self, owner: str, name: str, new_name: str, *, token: str | None = None) -> None:
		'''Rename the remote repository; local checkouts are unchanged.'''
		slug = self._get_slug(owner, name)
		self._get_slug(owner, new_name)
		self._gh(['api', '--hostname', self._HOST, '--method', 'PATCH', f'repos/{slug}', '-f', f'name={new_name}'], token=token)
