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

	_HOST              = 'github.com'                             # GitHub host for remote operations.
	_OWNER_PATTERN     = re.compile(r'[A-Za-z0-9][A-Za-z0-9-]*')  # Repository owner syntax.
	_NAME_PATTERN      = re.compile(r'[A-Za-z0-9_.-]+')           # Repository name syntax.
	_RESERVED_NAMES    = ('.', '..')                              # Invalid filesystem-like repository names.
	_TOKEN_PATTERN     = re.compile(r'\S+')                       # Nonempty credentials without whitespace.
	_NOT_FOUND_PATTERN = re.compile(r'HTTP/\S+ 404\b')            # GitHub repository lookup returned 404.

	_DIRTY_TRACKED  = 'Uncommitted tracked files prevent Git synchronization'  # Exact pull refusal.
	_INITIAL_COMMIT = 'Initial commit'                                        # Message for independent source snapshots.

	_REMOTE_URL_PATTERN = re.compile(  # Supported GitHub upstream URL forms.
		r'(?:https://{host}/|ssh://git@{host}/|git@{host}:)([^/]+)/([^/]+)'.format(host=re.escape(_HOST))
	)

	_REPOSITORIES_QUERY = (  # Paginated discovery of repository names and descriptions.
		'''query($owner: String!, $endCursor: String) {
			repositoryOwner(login: $owner) {
				repositories(first: 100, after: $endCursor, ownerAffiliations: OWNER) {
					nodes { name description }
					pageInfo { hasNextPage endCursor }
				}
			}
		}'''
	)

	_REPOSITORIES_PROJECTION = '.data.repositoryOwner.repositories.nodes[] | [.name, .description] | @json'  # Native gh output format.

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
			if self.is_valid_token(token):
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

	# Execute Git or GitHub commands and return text or an unchecked native result.
	# ----------------------------------------------------------------------
	async def _run(
		self,
		cmd,
		*,
		path       = None,
		executable = 'git',
		timeout    = None,
		check      = True,
		token      = None
	):
		arguments = [executable]

		if path is not None:
			path = os.path.realpath(path)
			arguments.extend(['-C', path, '--git-dir=.git', '--work-tree=.'])

		arguments.extend(cmd)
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

		if check:
			if result.returncode == 0:
				value = result.stdout.strip()
			else:
				is_valid_path = path is None or await self.is_cloned(path)

				if is_valid_path:
					try:
						result.check_returncode()
					except subprocess.CalledProcessError as error:
						for output in (error.stdout, error.stderr):
							if output.strip():
								error.add_note(output.strip())

						raise
				else:
					raise ValueError(f'Expected a Git working checkout root: {path}')
		else:
			value = result

		return value

	# Resolve the configured upstream and its remote on each operation.
	# ----------------------------------------------------------------------
	async def _upstream(self, path):
		upstream = await self._run(['rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{upstream}'], path=path)
		branch   = (await self._run(['symbolic-ref', 'HEAD'], path=path)).removeprefix('refs/heads/')
		remote   = await self._run(['config', '--get', f'branch.{branch}.remote'], path=path)

		return upstream, remote

	# Serialize concurrent pulls and pushes of one working tree, not unrelated trees.
	# ----------------------------------------------------------------------
	def _checkout_lock(self, path):
		lock = self._checkout_locks.get(path)

		if lock is None:
			lock = asyncio.Lock()
			self._checkout_locks[path] = lock

		return lock

	# Validate the coordinates of an owner or one repository.
	# ----------------------------------------------------------------------
	def _get_slug(self, owner, *names):
		is_name = len(names) <= 1 and all(
			isinstance(name, str)
			and self._NAME_PATTERN.fullmatch(name) is not None
			and name not in self._RESERVED_NAMES
			for name in names
		)

		if self.is_valid_owner(owner) and is_name:
			result = '/'.join((owner, *names))
		else:
			raise ValueError(f'Invalid GitHub repository coordinates: {owner!r}, {names!r}')

		return result

	# Derive the canonical HTTPS address from repository identity.
	# ----------------------------------------------------------------------
	def _to_url(self, owner, name):
		return f'https://{self._HOST}/{self._get_slug(owner, name)}.git'

	# Recover repository coordinates from supported GitHub remote addresses.
	# ----------------------------------------------------------------------
	def _from_url(self, url):
		match = self._REMOTE_URL_PATTERN.fullmatch(url)

		if match is not None:
			owner, name = match.groups()
			name        = name.removesuffix('.git')
			self._get_slug(owner, name)
		else:
			raise ValueError('Expected a GitHub upstream remote')

		return owner, name

	# ======================================================================
	# PUBLIC METHODS
	# ======================================================================

	# Check GitHub owner syntax before repository operations or configuration binding.
	# ----------------------------------------------------------------------
	def is_valid_owner(
		self,
		owner : str  # Candidate repository owner.
	) -> bool:
		return isinstance(owner, str) and self._OWNER_PATTERN.fullmatch(owner) is not None

	# Check an explicit GitHub credential without authenticating or storing it.
	# ----------------------------------------------------------------------
	def is_valid_token(
		self,
		token : str  # Candidate operation credential.
	) -> bool:
		return isinstance(token, str) and self._TOKEN_PATTERN.fullmatch(token) is not None

	# Clone an explicitly named GitHub repository into the selected path.
	# ----------------------------------------------------------------------
	async def clone(
		self,
		owner   : str,                  # Repository owner.
		name    : str,                  # Repository name.
		path    : str,                  # Destination checkout path.
		timeout : float | None = None,  # Network command timeout in seconds.
		*,
		token   : str | None   = None   # Operation-specific credentials.
	) -> str:
		url = self._to_url(owner, name)
		await self._run(['clone', '--quiet', '--', url, path], timeout=timeout, token=token)

		return path

	# Check staged, unstaged and untracked changes before replacing a checkout.
	# ----------------------------------------------------------------------
	async def is_clean(
		self,
		path : str  # Exact working checkout root.
	) -> bool:
		return not await self._run(['status', '--porcelain', '--untracked-files=all', '--ignore-submodules=none'], path=path)

	# Save the working tree and index using the native Git stash stack.
	# ----------------------------------------------------------------------
	async def stash(
		self,
		path : str  # Exact working checkout root.
	) -> str | None:
		result = None

		if not await self.is_clean(path):
			await self._run(['stash', 'push', '--include-untracked'], path=path)

			if await self.is_clean(path):
				result = await self._run(['rev-parse', '--verify', 'refs/stash'], path=path)
			else:
				raise RuntimeError('Working tree remains dirty after stash')

		return result

	# Restore and consume the selected native stash, including its index.
	# ----------------------------------------------------------------------
	async def unstash(
		self,
		path   : str,               # Exact working checkout root.
		handle : str | None = None  # Stash commit SHA; None selects the latest.
	) -> None:
		stashes = (await self._run(['stash', 'list', '--format=%H'], path=path)).splitlines()

		if stashes:
			if handle is None or handle in stashes:
				index = stashes.index(handle) if handle is not None else 0
				await self._run(['stash', 'pop', '--index', f'stash@{{{index}}}'], path=path)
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
		_, remote = await self._upstream(path)
		url       = await self._run(['config', '--get', f'remote.{remote}.url'], path=path)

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
		_, remote = await self._upstream(path)

		await self._run(['remote', 'set-url', '--', remote, url], path=path)

	# Update one checkout using the requested upstream synchronization policy.
	# ----------------------------------------------------------------------
	async def pull(
		self,
		path    : str,                   # Exact working checkout root.
		*,
		exact   : bool         = False,  # Match upstream HEAD, including rewinds.
		timeout : float | None = None,   # Network command timeout in seconds.
		token   : str | None   = None    # Operation-specific credentials.
	) -> str:
		path = os.path.realpath(path)

		async with self._checkout_lock(path):
			if exact:
				if not await self._run(['status', '--porcelain', '--untracked-files=no'], path=path):
					upstream, remote = await self._upstream(path)
					await self._run(['fetch', '--quiet', '--no-tags', remote], path=path, timeout=timeout, token=token)

					if not await self._run(['status', '--porcelain', '--untracked-files=no'], path=path):
						commit  = await self._run(['rev-parse', '--verify', upstream + '^{commit}'], path=path)
						current = await self._run(['rev-parse', 'HEAD'], path=path)

						if current != commit:
							await self._run(['reset', '--hard', '--quiet', commit], path=path)
					else:
						raise RuntimeError(self._DIRTY_TRACKED)
				else:
					raise RuntimeError(self._DIRTY_TRACKED)
			else:
				await self._run(['pull', '--ff-only', '--quiet'], path=path, timeout=timeout, token=token)

			result = await self._run(['rev-parse', 'HEAD'], path=path)

		return result

	# Commit the selected checkout's complete non-ignored changes locally.
	# ----------------------------------------------------------------------
	async def commit(
		self,
		path    : str,  # Exact working checkout root.
		message : str   # Commit message.
	) -> str:
		is_message = isinstance(message, str) and bool(message.strip())

		if is_message:
			await self._run(['add', '--all', '--', '.'], path=path)
			await self._run(['commit', '--quiet', '-m', message], path=path)
			result = await self._run(['rev-parse', '--verify', 'HEAD'], path=path)
		else:
			raise ValueError('Expected a nonempty commit message')

		return result

	# Publish the current branch to its upstream, establishing it on first push.
	# ----------------------------------------------------------------------
	async def push(
		self,
		path    : str,                  # Exact working checkout root.
		*,
		timeout : float | None = None,  # Network command timeout in seconds.
		token   : str | None   = None   # Operation-specific credentials.
	) -> str:
		path = os.path.realpath(path)

		async with self._checkout_lock(path):
			branch = await self._run(['symbolic-ref', 'HEAD'], path=path)
			name   = branch.removeprefix('refs/heads/')
			remote, merge = [
				await self._run(['config', '--get', f'branch.{name}.{key}'], path=path, check=False)
				for key in ('remote', 'merge')
			]

			if remote.returncode == merge.returncode == 0:
				target, ref = remote.stdout.strip(), merge.stdout.strip()
			elif remote.returncode == merge.returncode == 1:
				target, = (await self._run(['remote'], path=path)).splitlines()
				ref = branch
			else:
				raise ValueError('Incomplete or invalid branch upstream configuration')

			is_upstream = bool(target) and ref.startswith('refs/heads/')

			if is_upstream:
				result = await self._run(['rev-parse', '--verify', 'HEAD'], path=path)
				await self._run([
					'push', '--quiet', '--no-force', '--no-follow-tags',
					'--set-upstream', '--', target, f'HEAD:{ref}'
				], path=path, timeout=timeout, token=token)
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
				['rev-parse', '--is-inside-work-tree'],
				path  = path,
				check = False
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
		owner    = self._get_slug(owner)
		response = await self._run([
			'api', 'graphql', '--hostname', self._HOST, '--paginate',
			'-f', f'query={self._REPOSITORIES_QUERY}', '-f', f'owner={owner}',
			'--jq', self._REPOSITORIES_PROJECTION
		], executable='gh', token=token)

		return dict(json.loads(line) for line in response.splitlines())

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
		probe = await self._run(['api', '--hostname', self._HOST, '--include', f'repos/{slug}'], executable='gh', check=False, token=token)

		if probe.returncode == 0:
			result = True
		elif self._NOT_FOUND_PATTERN.match(probe.stdout):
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
		history     : bool       = True,  # Preserve source ancestry; False creates a fresh root.
		from_token  : str | None = None,  # Optional source read credentials.
		to_token    : str | None = None   # Destination operation credentials.
	) -> None:
		slug       = self._get_slug(owner, name)
		visibility = '--private' if private else '--public'
		arguments  = ['repo', 'create', slug, visibility]

		if description is not None:
			arguments.extend(['--description', description])

		is_empty    = from_owner is None and from_name is None
		is_complete = from_owner is not None and from_name is not None

		if is_empty:
			await self._run(arguments, executable='gh', token=to_token)
		elif is_complete:
			with tempfile.TemporaryDirectory(prefix='almasi_git_') as path:
				await self.clone(from_owner, from_name, path, token=from_token)

				if not history:
					root = await self._run(['commit-tree', 'HEAD^{tree}', '-m', self._INITIAL_COMMIT], path=path)
					await self._run(['update-ref', 'HEAD', root], path=path)

				await self._run(arguments, executable='gh', token=to_token)
				await self._run(['push', '--quiet', '--no-follow-tags', '--', self._to_url(owner, name), 'HEAD'], path=path, token=to_token)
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
		await self._run(['api', '--hostname', self._HOST, '--method', 'DELETE', f'repos/{slug}'], executable='gh', token=token)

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
		await self._run(['api', '--hostname', self._HOST, '--method', 'PATCH', f'repos/{slug}', '-f', f'name={new_name}'], executable='gh', token=token)
