# Architecture: Git

`a.services.Git` is a Core Singleton service. No repository binding,
initialization or credential registry is needed. It owns GitHub repository
identity and URL construction, Git command execution and local checkout
recognition. The installed Git and GitHub CLI executables provide the actual
operations and authentication.

The [Git service API](git.md) defines remote operations in owner/name
coordinates and local operations in filesystem paths. URLs are internal.
The installer's private Git implementation independently owns library
acquisition and is not part of this contract.

## Local lifecycle

The owner-approved local replacement contract is check, delete, clone.
`replace_local` reuses `is_clean` and the existing `clone`; it never
provisions a remote or reimplements pull. Stash and unstash are explicit
native Git operations with stable SHA handles, not a framework registry.
A clean checkout may be replaced even when it contains stashes or local
commits; those and ignored files are deleted with the old checkout.
The caller owns that destructive intent. No new locks or execution
destinations are introduced. The new methods are async, using the existing
async command runner; directory deletion remains synchronous. See git.md for exact signatures and failure behavior.

- Clone derives the HTTPS address of the GitHub repository and returns the
  selected checkout path. Git creates necessary parent directories. Existing
  nonempty destinations are rejected by Git; reuse is the caller's decision.
- is_cloned recognizes an exact working checkout root, including a valid
  .git directory or gitfile. Missing paths, ordinary directories, nested
  subdirectories, invalid .git markers and bare repositories return False.
- get_remote and set_remote resolve the current branch's configured upstream.
  get_remote returns its GitHub (owner, name), not a URL. set_remote preserves
  branch tracking and explicitly configured push URLs.
- Pull defaults to fast-forward-only. exact=True matches upstream HEAD,
  including rewinds, and rejects dirty tracked files. Git reset --hard can
  remove untracked files that obstruct tracked paths; exact mode is intended
  only for dedicated deployment checkouts.

- Commit stages the complete non-ignored checkout change set and creates a
  local commit using native Git identity and signing configuration. No empty
  commit or automatic remote write.
- Push publishes only the current branch to its configured upstream; the first
  push establishes tracking (a sole configured remote is required if tracking
  is absent). Explicit refspecs avoid push.default changing the destination.
  No force push; native non-fast-forward rejection is preserved.

Repository and checkout operations are async and share one command runner for Git and gh.
The synchronous is_valid_owner and is_valid_token predicates own syntax validation
for Git and its consumers; neither performs authentication.
A checkout path constrains native commands to that exact .git and working tree.
Successful commands return stripped text; explicit unchecked probes retain the
native exit status and diagnostics. Failed checkout commands distinguish an
invalid checkout from a native operation failure without redundant checkout
probes before every command. Cancellation stops the active subprocess. Timeout is in seconds per network
command; None means no explicit timeout. Git failures propagate as
subprocess.CalledProcessError with diagnostics, asyncio.TimeoutError for
timeouts, or OSError for execution failures. Operations use argument vectors, not shells.

## Responsibility boundaries

The caller selects authorized repositories and paths, and coordinates remote
rename/deletion with local state. Git owns no project inventory, authorization
policy, or process supervision. Concurrent pulls and pushes of one checkout in one
event loop are serialized; other mutations and separate processes must be
coordinated by callers.

Optional per-operation tokens override authentication in the child process
only; the service stores no credentials. GitHub HTTPS uses a process-local
credential helper override, while gh receives GH_TOKEN. Source acquisition
in create_remote accepts independent from_token credentials; to_token applies
to the destination. With history=False, the existing temporary clone's HEAD
is replaced with a parentless commit over its exact tree before publishing.
No source repository mutation, filesystem copying, new method or registry. See the API documentation for exact contracts.

Automated commands disable client-side hooks and terminal prompts through
their subprocess environment. Git children inherit that setting; manual
commands and persistent configuration remain unchanged.
