# Git service

`a.services.Git` is a Singleton ready to use without initialization.
Remote repositories are identified by two separate strings, `owner` and
`name`, on github.com. A local checkout is identified by its filesystem
`path`. The service derives Git URLs internally. The installer's private
Git implementation is independent.

```python
from almasi import a

git = a.services.Git

if not git.exists_remote('owner', 'project'):
	git.create_remote('owner', 'project', from_owner='base', from_name='starter')

if not git.is_cloned('./project'):
	git.clone('owner', 'project', './project')
else:
	await git.pull('./project')
```

## Remote operations

- `list_remotes(owner: str, *, token=None) -> dict[str, str | None]`: map repository names to their GitHub descriptions
  (None when absent), for all repositories visible under the specified GitHub owner, including accessible private
  repositories. Reads all pages; no checkout or remote mutation.
- `exists_remote(owner: str, name: str, *, token=None) -> bool`: True means the remote is
  visible; False means GitHub returned HTTP 404, which can also indicate
  insufficient visibility. Other failures propagate.
- `create_remote(owner, name, from_owner=None, from_name=None, private=True, *, description=None, token=None) -> None`:
  create an empty repository when both source coordinates are omitted.
  When both are supplied, clone the source's default branch into a temporary
  checkout and push its history to the new independent repository, including
  across owners. Supplying just one source coordinate is invalid.
  No GitHub template or fork is required; the source is not modified.
  Explicit private=False requests public visibility. Optional description is
  the native GitHub repository description; None omits the description flag. If the initial push
  fails after creation, inspect the destination before retrying.
- `delete_remote(owner: str, name: str, *, token=None) -> None`: permanently delete the
  selected repository, without an interactive confirmation, retry or
  local deletion. Requires administration permission (or classic token
  delete_repo scope). All failures, including 404, propagate.
- `rename_remote(owner: str, name: str, new_name: str, *, token=None) -> None`: rename
  within the same owner, preserving the repository and its Git history.
  Local checkouts are not moved or modified.

## Local checkout operations

- `await acquire(owner, name, path, *, from_owner, from_name, token=None) -> str`:
  normalize the local path to absolute form and reject symbolic links in its
  components. An existing checkout must have the exact requested GitHub
  upstream; update it using ordinary fast-forward pull. For a missing path,
  create the remote from the supplied source only if it is not visible, then
  clone it. Return the absolute checkout path. Source coordinates are required
  for provisioning and unused when the destination already exists. Propagate
  native failures, including partial remote creation; do not retry or roll back
  automatically. Run outside the serving Thread because create and clone are
  synchronous. The caller must own the destination and exclude competing
  checkout mutations. Credentials follow the existing operation contracts.
  
```python
path = await git.acquire(
	'cloud',
	'project',
	'/checkout/project',
	from_owner = 'templates',
	from_name  = 'starter',
	token      = cloud_token
)
```


- `clone(owner, name, path, timeout=None, *, token=None) -> str`: clone the GitHub
  repository over HTTPS into a missing or empty path and return that path.
  The caller determines whether to reuse an existing checkout.
- `is_cloned(path: str) -> bool`: recognize an exact working checkout
  root, including one created by git init or a linked worktree.
- `await pull(path, *, exact=False, timeout=None, token=None) -> str`: return the final
  commit SHA. Default is fast-forward only. With exact=True, match upstream
  HEAD including rewinds, rejecting dirty tracked files. Use exact mode
  only for dedicated deployment checkouts.
- `commit(path: str, message: str) -> str`: stage all changes in the exact
  checkout (including new non-ignored files, renames and deletions), create a
  local commit and return its SHA. Requires configured Git author identity;
  a nonempty message is required. Native Git signing and ignore rules apply.
  Nothing to commit raises CalledProcessError; a failed commit may leave staged
  changes. Does not contact the remote.
- `await push(path, *, timeout=None, token=None) -> str`: publish the current
  branch to its configured remote and upstream branch and return the published
  local commit SHA. Establish upstream on the first push; if no branch tracking
  is configured, require exactly one remote and use the same branch name.
  Incomplete tracking or ambiguous remotes are rejected. Detached HEAD and
  unborn branches fail. Never force-push; a divergent remote rejects the update.
  Uncommitted changes are not published. Timeout and token follow pull's contract.
- `get_remote(path: str) -> tuple[str, str]`: return (owner, name) from the
  current branch's configured GitHub upstream (HTTPS or standard SSH).
  Requires an exact checkout root and a configured upstream. Unsupported
  hosts and local repository paths raise ValueError.
- `set_remote(path: str, owner: str, name: str) -> None`: update that
  upstream remote's fetch URL to the specified GitHub repository, preserving
  branch tracking and working files. Explicit push URLs are unchanged.
  Does not contact the remote.

Publish a complete checkout, including a newly cloned empty repository:

```python
git.create_remote('cloud', 'temporary', token=cloud_token)
git.clone('cloud', 'temporary', path, token=cloud_token)
# Write the desired files into the checkout.
commit = git.commit(path, 'Initial files')
assert await git.push(path, token=cloud_token) == commit
```

For an authorized coordinated rename:

```python
git.rename_remote('owner', 'old', 'new')
git.set_remote(path, 'owner', 'new')
```

The caller owns target authorization, coordination of local and remote
mutations, and recovery from partial failure. GitHub CLI (`gh`) and
appropriate Git credentials must be configured before remote operations.
Creation from a source requires read access to the source and create/push
access to the destination. Rename and deletion require administration
permission. No credential registry is introduced.

## Operation credentials

All network operations accept an optional keyword-only `token: str | None`.
With None, existing Git and gh authentication is unchanged. With a token,
only the operation's child environment receives GH_TOKEN and a GitHub HTTPS
credential helper override using gh. No global environment or persistent Git
configuration is modified. The token is not added to command arguments or
remote URLs. A token must be a nonempty string without whitespace.

For `create_remote` from a source, the source clone uses ordinary credentials;
`token` applies to destination creation and push. This allows reading a
private template with existing credentials and writing the destination with
an independently scoped token. For `pull`, the override applies to its network
command, not local inspection or reset. Tokens authenticate HTTPS, not SSH;
SSH remotes continue to use SSH credentials. Do not pass secrets to untrusted
checkouts or processes. Example:

```python
git.create_remote('cloud', 'project', from_owner='base', from_name='starter', token=cloud_token)
git.clone('cloud', 'project', path, token=cloud_token)
await git.pull(path, token=cloud_token)
```

Core Git commands disable client-side hooks and terminal prompts for their
subprocesses, including Git children started by gh. Normal manual commands,
persistent configuration and server-side checks are unchanged. Failed
checked commands preserve CalledProcessError and attach captured diagnostics.
See [Git architecture](architecture.git.md) for lifecycle details.
