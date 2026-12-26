# Lifecycle convergence findings

- Core master lib/lifecycle.py currently rejects repeated start with Already running, uses _running for readiness, and clears that flag before cleanup. The accepted docs/decisions.lifecycle.md on master supersedes those behaviors. Existing stop already cancels and awaits the lifetime; preserve partial acquisition cleanup and real release failures.
- Project master root/petal.py has a specialized repeated-start branch and separate domain-specific release validation. Only generic duplication is a candidate for removal; publication and release guarantees are not redundant.
- On 2026-12-25, GitHub reports Core #98 open draft (container-lifecycle -> master; mergeability not yet computed). Platform #17 (auth-user-identity -> master) is draft and has merge conflicts; #18 targets #17's branch and is draft/clean; #19 targets #18's branch and is draft/unstable. Clean mergeability is not a CI or review pass.
- The old Platform invariant requires a second ingress start to adjust labels after listener startup. Universal repeated-start no-op must not accidentally remove necessary ingress configuration behavior. Preserve the requirement and address the ownership distinction before changing it. Existing public Discovery readiness must not be replaced by Docker health alone.
- No implementation diff or test execution is claimed in this planning pass.
