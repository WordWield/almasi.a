# AGENTS.md

## Public API requires owner approval

This rule applies to the public API of every class in every Almasi project, including base classes, services, internal framework classes and their subclasses.

Before implementing a new class's public API, or adding, removing, renaming or changing any existing public API member, present the proposed contract to the project owner and obtain explicit approval. This includes public methods, properties, attributes and constants, as well as their signatures, accepted arguments, return values, semantics and lifecycle requirements. Explain the intention and necessity of the proposed change so the owner can make and remember the decision.

General approval to implement a class, feature or refactoring is not approval of additional public API decisions. Do not introduce an unapproved public member even provisionally in a review branch, nor conceal an API change as an implementation detail. If a new public contract becomes necessary during implementation, stop that part of the work and ask the owner before proceeding. Record approved contracts in the authoritative architecture documentation. Private implementation details that preserve the approved contract do not require separate approval.

## Canonical code style

Before writing, reviewing, or modifying code, read the current `code_style.md` directly from the `master` branch of `apodgorny/Knowledge`:

https://github.com/apodgorny/Knowledge/blob/master/code_style.md

This file is the sole authority for code style. Do not rely on copies in chats, project attachments, memory, or local directories: they may be outdated.

If the canonical file cannot be retrieved, report that limitation and do not claim compliance. Re-read the canonical file for each new code task rather than assuming previously retrieved rules are still current.

## Canonical architecture guidance

Read the current architecture guides directly from `apodgorny/Knowledge` before designing or modifying Almasi components:

- https://github.com/apodgorny/Knowledge/blob/master/almasi_style.md
- https://github.com/apodgorny/Knowledge/blob/master/arch_style.md

Do not maintain local copies of these guides. Repository-specific architecture remains documented in `docs/`.

## Descriptive CI job names

In every Almasi repository, give each GitHub Actions job an explicit descriptive `name` in the form `<repository name>: <purpose>`, for example `almasi.a: Core tests (Python 3.13)` or `almasi.o: Standard performance benchmark`. Include the matrix dimension when it distinguishes jobs. Use the full repository basename, including the `almasi.` prefix, so shared runner queues identify both the project and the actual work. Keep machine-facing job IDs stable; generic display names such as `tests`, `compare` or `verify` are insufficient.

## Shared CI runner economy

Self-hosted runners are shared with other projects. Do not enqueue redundant work. Run ordinary CI once per PR revision and on pushes to the default branch, not on both push and pull_request for the same working branch. Cancel superseded runs of the same workflow and ref using GitHub Actions concurrency. Keep experimental performance workflows opt-in; do not run expensive experiments automatically for every commit. Preserve required correctness checks and mandatory fresh performance records (especially in O). Do not cancel unrelated jobs or runs from other projects.

For Core's current review branches, request an experimental benchmark by applying the PR label `benchmark-stream` or `benchmark-tracker` (remove and reapply to repeat). The label trigger works before the workflow is merged into the default branch; `workflow_dispatch` is also available once the workflow exists there.
