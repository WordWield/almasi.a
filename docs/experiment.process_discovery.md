# Experiment: native container process discovery

## Frozen acceptance

- Publish only ALMASI_PROCESS_NAME through the existing Process.start().
  Do not change the constructor, other public APIs, or Container.
- In an actual Docker container, launch two named a.Process children using
  inherited and explicit environments. Verify name, original environment
  semantics, override of the reserved key and no caller mapping mutation.
- From a separate Docker exec, read only the name from native /proc/PID/environ.
  Compare to independent PID observations from the launched children.
- Include ordinary descendants and descendants that create new POSIX sessions.
  Demonstrate whether name alone or name plus session leadership suffices.
- Cross-check existing application-owned processes/name/pid/state.json,
  without introducing any new production state or registry. Verify completed
  processes disappear from /proc while their historical states survive.
- Do not claim that a successful fixture proves general discovery under PID
  reuse, supervisor crashes, arbitrary namespaces or untrusted processes.
  No remote Process handles or Container.processes implementation in this step.
