# Container Lifecycle findings

- Docker already owns healthcheck execution. Container can await native state and Lifecycle can publish the existing readiness boundary.
- Platform root Thread cancels its owned operations on shutdown. Container needs a dedicated daemon Thread so its native execution stays independent. Reuse Thread's existing daemon option and Lifecycle's declared destination; no extra Future or registry.
- A handle returned by Container.get must continue to stop an existing native instance without first starting it. Natural exit must leave a discoverable stopped instance, preserving the existing Docker contract.

- Initial Docker run 51544406295 exercised real acquisition, multiple handles, stop/removal, native termination and volume preservation before failing inside the pre-existing nested application fixture: yaspin was absent and the fixture still used synchronous Process APIs. Core Python tests passed (51544406291). Repair only that fixture and assert native health and independent caller lifetime.

- Both native suites passed at ba09c7e127d5297195ba823249bf78e1b94ea4ef. The existing dedicated Container Thread already provides the isolated execution destination; launching a temporary Thread for every Docker poll is redundant. A single generation-aware state read serves health acquisition and lifetime observation.
