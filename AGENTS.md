# AGENTS.md

## Public API requires owner approval

This rule applies to the public API of every class in every Almasi project, including base classes, services, internal framework classes and their subclasses.

Before implementing a new class's public API, or adding, removing, renaming or changing any existing public API member, present the proposed contract to the project owner and obtain explicit approval. This includes public methods, properties, attributes and constants, as well as their signatures, accepted arguments, return values, semantics and lifecycle requirements. Explain the intention and necessity of the proposed change so the owner can make and remember the decision.

General approval to implement a class, feature or refactoring is not approval of additional public API decisions. Do not introduce an unapproved public member even provisionally in a review branch, nor conceal an API change as an implementation detail. If a new public contract becomes necessary during implementation, stop that part of the work and ask the owner before proceeding. Record approved contracts in the authoritative architecture documentation. Private implementation details that preserve the approved contract do not require separate approval.

## Canonical code style

Before writing, reviewing, or modifying code, read the current `style.code.md` directly from the `master` branch of `WordWield/almasi.culture`:

https://github.com/WordWield/almasi.culture/blob/master/style.code.md

This file is the sole authority for code style. Do not rely on copies in chats, project attachments, memory, or local directories: they may be outdated.

If the canonical file cannot be retrieved, report that limitation and do not claim compliance. Re-read the canonical file for each new code task rather than assuming previously retrieved rules are still current.

## Canonical architecture guidance

Read the current architecture guides directly from `WordWield/almasi.culture` before designing or modifying Almasi components:

- https://github.com/WordWield/almasi.culture/blob/master/style.almasi.md
- https://github.com/WordWield/almasi.culture/blob/master/style.architecture.md

Do not maintain local copies of these guides. Repository-specific architecture remains documented in `docs/`.

## Canonical agent instructions

Before starting work, read and follow the current [Almasi Culture/AGENTS.md](https://github.com/WordWield/almasi.culture/blob/master/AGENTS.md) in full. It defines shared instructions for all Almasi projects. Follow the canonical [Almasi CI and shared runner economy](https://github.com/WordWield/almasi.culture/blob/master/style.git.md#almasi-ci-and-shared-runner-economy) rules. This local file adds repository-specific requirements.

## Core experimental benchmarks

For Core's current review branches, request an experimental benchmark by applying the PR label `benchmark-stream` or `benchmark-tracker` (remove and reapply to repeat). The label trigger works before the workflow is merged into the default branch; `workflow_dispatch` is also available once the workflow exists there.

## Codex review

Codex reviews, including automatic reviews, must assess adherence to the current applicable [Almasi Culture](https://github.com/WordWield/almasi.culture/blob/master/AGENTS.md) rules in addition to technical correctness. Read and follow the canonical [review requirements](https://github.com/WordWield/almasi.culture/blob/master/style.git.md#codex-review-of-culture-adherence).
