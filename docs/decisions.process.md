# Process decisions

## Objective

Extend the existing a.Process with named access across interpreter boundaries, independent lifetime, identity-safe termination and waiting, and bidirectional execution sufficient for CLI controllers in a live application. Core remains independent of App, CLI and controller semantics. Reuse existing Process, Thread, Future and native OS mechanisms where their contracts suffice. No implementation is authorized by this decision session.

## Accepted decisions

None yet.

## Planned questions (pending)

1. Scope: cooperative Python processes for named remote execution, or arbitrary OS commands with a remote management owner.
2. Ownership after the launching client exits, preserving the required completion semantics.
3. Name scope, uniqueness, generation identity and stale-handle safety.
4. Execution contract: operation identity, argument/result serialization, authorization and error propagation; compare Thread.run and Function.
5. Input/output: whether remote stdin is necessary and how existing stdout/stderr contracts survive.
6. Exact start/get/run/stop/wait contract, readiness, cancellation and abnormal termination.

Question 1 recommendation (not accepted): retain existing local Process behavior, and restrict the new remote execution capability to cooperating Python processes; shell commands do not need a second RPC mechanism. This does not decide the concrete launch/ownership mechanism or relax the existing wait contract.

Record accepted answers individually before proceeding. Update this plan explicitly if a decision creates necessary additional questions.
