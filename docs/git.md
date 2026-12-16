# Git service

`a.services.Git` is a Singleton ready to use without initialization.
Remote repositories are identified by two separate strings, `owner` and
`name`, on github.com. A local checkout is identified by its filesystem
`path`. The service derives Git URLs internally. The installer's private
Git implementation is independent. Repository and checkout operations are async; await them.
The two syntax predicates below are synchronous and require no initialization.

```python
from almasi import a

git = a.services.Git

if not await git.exists_remote('owner', 'project'):
	await git.create_remote('owner', 'project', from_owner='base', from_name='starter')

if not await git.is_cloned('./project'):
	await git.clone('owner', 'project', './project')
else:
	await git.pull('./project')
```

## Configuration validation

- `is_valid_owner(owner: str) -> bool`: check the existing owner syntax
  `[A-Za-z0-9][A-Za-z0-9-]*`.
- `is_valid_token(token: str) -> bool`: check for a nonempty string without
  whitespace. None, non-string values and malformed strings return False.

Both predicates perform syntax checks only, without network access,
credential storage or authentication. They do not establish existence,
permissions or token validity at GitHub. Git operations continue to accept
None for optional credentials, using the existing authentication mechanism.
Callers requiring explicit credentials must reject None using the predicate.

```python
git = a.services.Git
assert git.is_valid_owner('example-owner')
assert not git.is_valid_token('')
```

## Remote operations

- `await list_remotes(owner: str, *, token=None) -> dict[str, str | None]`: map repository names to their GitHub descriptions
  (None when absent), for all repositories visible under the specified GitHub owner, including accessible private
  repositories. Reads all pages; no checkout or remote mutation.
- `await exists_remote(owner: str, name: str, *, token=None) -> bool`: True means the remote is
  visible; False means GitHub returned HTTP 404, which can also indicate
  insufficient visibility. Other failures propagate.
- `await create_remote(owner, name, from_owner=None, from_name=None, private=True, *, description=None, history=True, from_token=None, to_token=None) -> None`:
  create an empty repository when both source coordinates are omitted.
  When both are supplied, clone the source's default branch into a temporary
  checkout and push its current branch to the new independent repository,
  including across owners. With history=True (default), preserve its ancestry.
  With history=False, create one fresh root commit from the exact source Git
  tree and publish only that branch, without the original commits or tags.
  This mode requires configured Git author and committer identities. It copies
  tracked source content, not local changes; committed secrets, data, LFS pointers
  and submodule references are not automatically filtered. Supplying just one source coordinate is invalid.
  No GitHub template or fork is required; the source is not modified.
  Explicit private=False requests public visibility. Optional description is
  the native GitHub repository description; None omits the description flag. If the initial push
  fails after creation, inspect the destination before retrying.
- `await delete_remote(owner: str, name: str, *, token=None) -> None`: permanently delete the
  selected repository, without an interactive confirmation, retry or
  local deletion. Requires administration permission (or classic token
  delete_repo scope). All failures, including 404, propagate.
- `await rename_remote(owner: str, name: str, new_name: str, *, token=None) -> None`: rename
  within the same owner, preserving the repository and its Git history.
  Local checkouts are not moved or modified.

## Local checkout operations

- `await is_clean(path: str) -> bool`: True only when the working tree
  and index have no changes, including untracked non-ignored files.
  Includes submodule changes even when local configuration hides them.
  Requires an exact Git checkout; invalid paths raise.
- `await stash(path: str) -> str | None`: native stash push including
  untracked non-ignored files; return the stable stash commit SHA, or None
  when already clean. Git identity and a valid HEAD are required when saving.
  Ignored files are not saved. Native failures propagate. Git cannot stash
  changes inside submodules; if the working tree remains dirty after stash,
  raise RuntimeError rather than return a misleading handle. Any stash
  created by Git before that refusal remains available.
- `await unstash(path: str, handle: str | None = None) -> None`:
  restore the selected stash and its index using native stash pop --index.
  None selects the latest stash. A SHA selects the matching entry even if
  newer entries exist. Successful restoration consumes that entry;
  conflicts propagate and retain the stash. Missing entries raise LookupError.
- `await replace_local(remote: tuple[str, str], local_path: str, *, token=None) -> str`:
  remote is (owner, name), never a URL. Normalize the path and reject symbolic
  links; require an existing destination to be a clean Git checkout.
  Delete that checkout, then invoke the existing clone operation.
  An absent destination is cloned directly. Return the absolute path.
  The remote is never created or modified. **Replacement destroys the old
  .git directory, including local-only commits, branches and existing stashes,
  and removes ignored files.** Stash presence does not prohibit replacement.
  If clone fails after deletion, the old checkout is gone. The caller must
  own the destination and exclude competing mutations. Filesystem deletion is synchronous; clone is asynchronous. No worker
  threads or additional locks are introduced.

```python
if await git.is_clean(path):
	await git.replace_local(('owner', 'repository'), path)

handle = await git.stash(path)
if handle is not None:
	await git.unstash(path, handle)
```


- `await clone(owner, name, path, timeout=None, *, token=None) -> str`: clone the GitHub
  repository over HTTPS into a missing or empty path and return that path.
  The caller determines whether to reuse an existing checkout.
- `await is_cloned(path: str) -> bool`: recognize an exact working checkout
  root, including one created by git init or a linked worktree.
- `await pull(path, *, exact=False, timeout=None, token=None) -> str`: return the final
  commit SHA. Default is fast-forward only. With exact=True, match upstream
  HEAD including rewinds, rejecting dirty tracked files. Use exact mode
  only for dedicated deployment checkouts.
- `await commit(path: str, message: str) -> str`: stage all changes in the exact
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
- `await get_remote(path: str) -> tuple[str, str]`: return (owner, name) from the
  current branch's configured GitHub upstream (HTTPS or standard SSH).
  Requires an exact checkout root and a configured upstream. Unsupported
  hosts and local repository paths raise ValueError.
- `await set_remote(path: str, owner: str, name: str) -> None`: update that
  upstream remote's fetch URL to the specified GitHub repository, preserving
  branch tracking and working files. Explicit push URLs are unchanged.
  Does not contact the remote.

Publish a complete checkout, including a newly cloned empty repository:

```python
await git.create_remote('cloud', 'temporary', token=cloud_token)
await git.clone('cloud', 'temporary', path, token=cloud_token)
# Write the desired files into the checkout.
commit = await git.commit(path, 'Initial files')
assert await git.push(path, token=cloud_token) == commit
```

For an authorized coordinated rename:

```python
await git.rename_remote('owner', 'old', 'new')
await git.set_remote(path, 'owner', 'new')
```

The caller owns target authorization, coordination of local and remote
mutations, and recovery from partial failure. GitHub CLI (`gh`) and
appropriate Git credentials must be configured before remote operations.
Creation from a source requires read access to the source and create/push
access to the destination. Rename and deletion require administration
permission. No credential registry is introduced.

## Operation credentials

Network operations accept an optional keyword-only `token: str | None`,
except `create_remote`, which uses `from_token` and `to_token`.
With None, existing Git and gh authentication is unchanged. With a token,
only the operation's child environment receives GH_TOKEN and a GitHub HTTPS
credential helper override using gh. No global environment or persistent Git
configuration is modified. The token is not added to command arguments or
remote URLs. A token must be a nonempty string without whitespace.

For `create_remote` from a source, `from_token` scopes authentication to the
source clone (None uses ordinary credentials); `to_token` applies to destination
creation and push. This allows reading a
private template with existing credentials and writing the destination with
an independently scoped token. For `pull`, the override applies to its network
command, not local inspection or reset. Tokens authenticate HTTPS, not SSH;
SSH remotes continue to use SSH credentials. Do not pass secrets to untrusted
checkouts or processes. Example:

```python
await git.create_remote('cloud', 'project', from_owner='base', from_name='starter', to_token=cloud_token)
await git.clone('cloud', 'project', path, token=cloud_token)
await git.pull(path, token=cloud_token)
```

Core Git commands disable client-side hooks and terminal prompts for their
subprocesses, including Git children started by gh. Normal manual commands,
persistent configuration and server-side checks are unchanged. Failed
checked commands preserve CalledProcessError and attach captured diagnostics.
See [Git architecture](architecture.git.md) for lifecycle details.
