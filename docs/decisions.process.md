# Process decisions

## Objective

Extend the existing a.Process with named access across interpreter boundaries, independent lifetime, identity-safe termination and waiting, and bidirectional execution sufficient for CLI controllers in a live application. Core remains independent of App, CLI and controller semantics. Reuse existing Process, Thread, Future and native OS mechanisms where their contracts suffice. No implementation is authorized by this decision session.

## Accepted decisions

1. Scope (owner approved): remote execution is for cooperating Python processes only. Preserve the existing ordinary Process contract, including arbitrary OS command launch. Do not introduce a second remote shell execution mechanism.

2. Ownership (owner approved): each independently living Process retains its own dedicated parent/owner interpreter after the launching command exits. Reuse the existing child ownership, output capture, wait and completion machinery; no shared manager or registry. The owner and the cooperating target are distinct OS processes. The exact startup handoff and owner-failure behavior remain pending.

3. Identity (owner approved): at most one live remotely accessible Process per name; names may be reused after retirement. Each acquired handle binds to an immutable execution identity, symmetric with Container, and cannot address a replacement. No separate registry. Preserve ordinary local Process semantics. The exact private namespace/address, authorization, and crash recovery remain to be established.

## Planned questions (pending)

4. Execution contract: operation identity, argument/result serialization, authorization and error propagation; compare Thread.run and Function.
5. Input/output: whether remote stdin is necessary and how existing stdout/stderr contracts survive.
6. Exact start/get/run/stop/wait contract, readiness, cancellation and abnormal termination.

Question 4 recommendation (not accepted): transmit a symbolic operation name and serialized arguments to an explicitly supplied receiving-side dispatcher, not a caller's Python object or executable code. Core owns the communication and identity-safe request/response mechanics; the consumer owns operation resolution, admission and execution affinity. Function currently identifies local callable objects (including owner identity via id), not remote objects. Alternative: resolve importable qualified functions in the receiving interpreter, with an explicitly restricted callable set. Neither alternative should deserialize arbitrary executable objects. Exact public signatures and serialization contract remain pending.

Record accepted answers individually before proceeding. Update this plan explicitly if a decision creates necessary additional questions.
