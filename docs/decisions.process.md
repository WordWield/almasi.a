# Process decisions

## Objective

Extend the existing a.Process with named access across interpreter boundaries, independent lifetime, identity-safe termination and waiting, and bidirectional execution sufficient for CLI controllers in a live application. Core remains independent of App, CLI and controller semantics. Reuse existing Process, Thread, Future and native OS mechanisms where their contracts suffice. No implementation is authorized by this decision session.

## Accepted decisions

1. Scope (owner approved): remote execution is for cooperating Python processes only. Preserve the existing ordinary Process contract, including arbitrary OS command launch. Do not introduce a second remote shell execution mechanism.

## Planned questions (pending)

2. Ownership after the launching client exits, preserving the required completion semantics.
3. Name scope, uniqueness, generation identity and stale-handle safety.
4. Execution contract: operation identity, argument/result serialization, authorization and error propagation; compare Thread.run and Function.
5. Input/output: whether remote stdin is necessary and how existing stdout/stderr contracts survive.
6. Exact start/get/run/stop/wait contract, readiness, cancellation and abnormal termination.

Question 2 recommendation (not accepted): retain a dedicated per-instance owner interpreter running the existing Process lifecycle after the initiating client exits. This is not a shared manager or registry. The alternative is a self-owned cooperative Python process, with OS-specific exit observation and no guaranteed native exit status for non-child observers. The scope decision does not resolve ownership or the remote wait contract.

Record accepted answers individually before proceeding. Update this plan explicitly if a decision creates necessary additional questions.
