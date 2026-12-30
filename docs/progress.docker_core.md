# Native Core Docker implementation

Objective: native a.Image and a.Container; no Git, Loader or App knowledge in Container; PersistentLifecycle unchanged; no unnecessary Docker specialization.

- [ ] Core native implementation and Lifecycle readiness/cancellation; pass native regression and Engine CI.
- [ ] Migrate CLI and Platform consumers to explicit image acquisition and application-owned startup; remove duplicate Container from almasi.docker and verify inherited namespace identity.
- [ ] Verify dependent integration and net production delta; review PRs and merge only after acceptance.

Iteration 1: Core candidate prepared, CI not yet verified. No downstream changes or merge.

Iteration 2: native Engine green; replaced obsolete Core absence assertion. Fresh complete CI pending.
