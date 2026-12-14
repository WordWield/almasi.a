# Docker service acceptance

The approved public API consists of nine methods only. Preserve existing
Core services, Process, Log, Stream and Loader. No Docker connection is
required for native Core tests or resolving the Singleton. Docker remains
the source of container state and output. The Core service shall not
maintain a container registry, Docker-specific model classes, a live log
collector or a second log store.

A real Engine test uses disposable containers and a native Almasi
application. Verify create does not start, start, state equality to
native inspect, list with labels including stopped containers, rejection
of forced deletion, graceful stop with actual exit code, deletion,
absence semantics, separate stdout/stderr, Unicode, original timestamps,
inclusive subsecond filtering, future bound, and retained output after
stop. Compare output to native SDK. Verify that an actual Almasi
application within a container retains native Process child Log behavior.

Ordinary CI runs on the existing Core runner without requiring Docker.
The focused Engine workflow uses GitHub-hosted Linux and the same native
Tester. All test containers must be removed even on failure. No production
ontology or remote repositories are touched.
