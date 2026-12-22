# Process decisions

## Objective

Extend the existing a.Process with named access across interpreter boundaries, independent lifetime, identity-safe termination and waiting, and bidirectional execution sufficient for CLI controllers in a live application. Core remains independent of App, CLI and controller semantics. Reuse existing Process, Thread, Future and native OS mechanisms where their contracts suffice. No implementation is authorized by this decision session.

## Accepted decisions

1. Scope (owner approved): remote execution is for cooperating Python processes only. Preserve the existing ordinary Process contract, including arbitrary OS command launch. Do not introduce a second remote shell execution mechanism.

2. Ownership (owner approved): each independently living Process retains its own dedicated parent/owner interpreter after the launching command exits. Reuse the existing child ownership, output capture, wait and completion machinery; no shared manager or registry. The owner and the cooperating target are distinct OS processes. The exact startup handoff and owner-failure behavior remain pending.

## Planned questions (pending)

3. Name scope, uniqueness, generation identity and stale-handle safety.
4. Execution contract: operation identity, argument/result serialization, authorization and error propagation; compare Thread.run and Function.
5. Input/output: whether remote stdin is necessary and how existing stdout/stderr contracts survive.
6. Exact start/get/run/stop/wait contract, readiness, cancellation and abnormal termination.

Question 3 recommendation (not accepted): remote named processes share a private runtime namespace within the current OS-user/environment boundary, with at most one live remotely accessible instance per name. The name may be reused after retirement, but a returned handle binds to one immutable execution identity, not a PID or a later name lookup. Use the native Unix endpoint and lifetime-owned exclusion rather than a separate process registry; if the endpoint path is reused, verify the generation on the same connected channel before any operation. Preserve the existing local-only duplicate-name contract. Alternative: restrict names to generated one-execution identifiers; this simplifies reuse semantics but limits human-chosen names. Concrete address encoding, access permissions, crash recovery and lifecycle details remain pending.

Record accepted answers individually before proceeding. Update this plan explicitly if a decision creates necessary additional questions.
