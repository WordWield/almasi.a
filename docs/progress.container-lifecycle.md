# Container Lifecycle

Owner approved: Container inherits Lifecycle; the first await is readiness, the second is termination. Keep independent native execution and remove Platform's public readiness probe.

- [ ] Container implements native Lifecycle and readiness; verify native tests.
- [ ] Remove Platform readiness mechanism and use Container.start.
- [ ] Complete Access and Traefik integration in Platform.

Core base: 123c9f2f0ce3dd80c3f9b51969bd2b521e22e757. No merge or deployment. Docker verification pending.
