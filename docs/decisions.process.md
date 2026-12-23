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

Question 4 historical recommendation (not accepted; withdrawn by the subsequent scope clarification below): transmit a symbolic operation name and serialized arguments to an explicitly supplied receiving-side dispatcher, not a caller's Python object or executable code. Core owns the communication and identity-safe request/response mechanics; the consumer owns operation resolution, admission and execution affinity. Function currently identifies local callable objects (including owner identity via id), not remote objects. Alternative: resolve importable qualified functions in the receiving interpreter, with an explicitly restricted callable set. Neither alternative should deserialize arbitrary executable objects. Exact public signatures and serialization contract remain pending.

Record accepted answers individually before proceeding. Update this plan explicitly if a decision creates necessary additional questions.

## Owner clarifications after the decision session

- Process is universal: ordinary native executables and Almasi applications
  use the same launch and ownership contract. Only code capable of receiving
  an application-level invocation can execute one.
- The constructor accepts `daemon=False` by default. CLI start uses
  `daemon=True`; the launched execution may outlive the initiating
  interpreter. The ordinary mode remains owned by Lifecycle.
- The discovery name contains the native target PID, not the owner's PID.
  `a.Process[name]` and `a.Process[pid]` return a Process or None.
- The executing code does not create, own, manage or clean up Process
  communication infrastructure. Core must remain independent of App.
- The owner has deferred the abnormal parent-death invariant. Do not claim
  it is already guaranteed by ordinary subprocess ownership.

## Redesign plan (proposed, not authorization to implement)

PR #97 was closed without merge at the owner's request. Its branch was
restored to the exact original master tree (commit 663b29415465216093e4a07612a00b4a1633d369).
The rejected experiment added 410 production lines by implementing a
second lifecycle and private request/response machinery inside Process.
Passing behavioral tests did not establish architectural simplicity.

Preserve the existing Popen acquisition, pipe capture, native completion,
signal/stop policy, history carriers and Lifecycle/Future contracts.
Distinguish ownership of one execution from the location of its caller.
Do not create another process type or a parallel registry.

1. Identity and admission. Produce the smallest diff that changes the
   existing socket name to the native child PID. Hold existing admission
   exclusion through child acquisition and publication; prove duplicate
   names, failed launch, retirement, stale identity and PID reuse.
   Do not mistake a native PID for proof of a live owning endpoint.
2. Independent lifetime. Prototype a fresh owner interpreter only for
   daemon=True. It must invoke the same existing ordinary Process lifecycle
   rather than implement capture, stopping or completion again. Reuse
   native startup/descriptor handoff and demonstrate readiness, rollback,
   ordinary ownership, and survival of the initiator's exit. Resolve the
   existing application history deletion rule for independent owners and
   any filter serialization limitation before choosing the production diff.
3. Access. Prototype a connected handle to the existing execution. A
   connected identity must never resolve a replacement by name or PID.
   Reuse the owner's actual operations and terminal outcome; no second
   stop policy, state machine, persistent registry or per-handle polling
   loop. Establish the minimum control exchange and Future observation
   contract before adding it. A native Python object cannot be shared
   between independent interpreters.
4. CLI integration. Inspect and reuse existing App operation publication
   and dispatch for a cooperating target. A Process owner cannot invoke
   a function in an arbitrary executable's address space. Do not move
   App-specific dispatch into Core or add a second catalog. Demonstrate
   start, lookup, a controller call in the running App, and stop.

Current reuse findings: Core has Lifecycle, Thread, Future, Process and
a filesystem socket reservation, but no existing generic RPC implementation.
O's Unix transport relays ontology invalidation sets, not requests/results.
App's existing Protocol, Proxy and Transport are higher-layer contracts;
the current Proxy accepts HTTP(S) addresses, not generic Core IPC. Do not
assume these are interchangeable or import the higher layers from Core.

Implementation gate for every stage: show the exact proposed production
diff and its total delta first; distinguish genuinely new capabilities
from duplicated behavior. If the diff expands unexpectedly, stop and
redesign, rather than move lines elsewhere or add another abstraction.
Preserve every approved invariant and obtain approval for any additional
public API or new production entity. Test native behavior on Linux/macOS
and actual Project/Tunnel consumers before merge. No implementation,
new production class or new protocol has been authorized by this plan.

## Conflict resolution session

Owner clarification: Process must not implement RPC. Its communication responsibility is a bidirectional Unix socket channel; message interpretation, method invocation, and argument/result serialization are outside its responsibility. The earlier unaccepted RPC recommendation is withdrawn. The eventual CLI goal remains a system-level goal, not a Core RPC requirement.

Implementation remains suspended. Pending question 1: whether a Process discovered in another interpreter must expose the same owner-controlled stop and terminal Lifetime Future contract as a locally created Process, or only identity and access to the channel. Do not assume a native Python object is shared across interpreters. Pending subsequent questions: ownership handoff in daemon mode, and the exact channel access contract. No answer to these questions has been accepted yet.

## Scope reduction after Question 1

The owner rejected pursuing full indistinguishability of a discovered Process and the original owning Process as not worth its complexity. Do not introduce cross-interpreter Future replication, remote stdin equivalence, or an additional lifecycle mechanism merely for this symmetry. The existing local Process and Future contracts remain unchanged. The minimal discovery/access contract and independent startup remain to be agreed; this rejection does not authorize a new API or implementation.

## Final scope decision (2026-12-23)

Owner approved ending the socket-registry and remote CLI experiment and reverting only Core #96 and Tunnel #7. The previously proposed cross-interpreter lookup, communication API, independent daemon startup and remote CLI controller design are suspended, not requirements for further implementation. The socket registry decision is explicitly superseded. Preserve the existing foreground CLI and local Process Lifecycle contract, including the Project #34 and Tunnel #6 integrations. Core master revert 6fbd7af3732436c496ae255539b775550c3e2584 and Tunnel master revert 14a0755415876a0835dc9f90e7b089f39106e9f5 restore the exact respective pre-registry trees. No additional implementation is authorized.
