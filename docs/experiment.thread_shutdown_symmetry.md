# Thread admission cancellation symmetry (experiment)

Frozen acceptance before execution:
- Actual native Core Thread/Future/Resource/View/FileManager on Python 3.11 and 3.13.
- Baseline: delayed accepted work is cancelled by shutdown; an otherwise valid
  submission during/after shutdown raises the existing RuntimeError.
- Candidate: replace only the rejecting branch in an isolated checkout copy
  with Future() followed by cancel(). No runtime source changes in Git.
- Stopping and stopped submissions must return immutable CANCELLED Futures,
  never execute callables, support synchronous/asynchronous retrieval and
  group observation, and preserve invalid argument and restart errors.
- Gate a real View callback after publication and before Thread.run. Release
  it only after destination termination and removal of the consumer's View
  reference. Native source matching, not a simulated Thread or Resource.
- Full existing Core suite passes on baseline and candidate, without changing
  assertions. Existing Thread, Future and View tests remain unchanged.
- Audit callers separately; the experiment does not establish compatibility
  for consumers expecting synchronous rejection or treating a returned Future
  as proof that execution was admitted.
- No production changes, no new API, no UI changes. Do not merge the experiment.
