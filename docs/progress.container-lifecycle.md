# Container Lifecycle

Owner approved: Container inherits Lifecycle; the first await is readiness, the second is termination. Keep independent native execution and remove Platform's public readiness probe.

- [x] Container implements native Lifecycle and readiness; native Python and Docker tests passed at ba09c7e127d5297195ba823249bf78e1b94ea4ef (51544905012, 51544904874).
- [ ] Remove Platform readiness mechanism and use Container.start.
- [ ] Complete Access and Traefik integration in Platform.

Core base: 123c9f2f0ce3dd80c3f9b51969bd2b521e22e757. No merge or deployment. Docker verification pending.

Iteration evidence: Core Python tests passed at 6118e4a9f10e11882d9d7eed4cf7cd6211ac5bfe (51544406291). Real Docker tests reached the existing nested application fixture, which lacked yaspin (51544406295). Correct its dependency installation and obsolete synchronous Process usage; verify health readiness, independence from caller Thread and cancellation using the existing integration test. No additional test workflow.

Owner requested further simplification: execute native Docker inspection directly on Container's already dedicated Thread; consolidate generation validation in one native state read. Recheck the changed revision.
