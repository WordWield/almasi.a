# Scoped file descriptor experiment

Review-only replacement of the previous permanent descriptor experiment on #42.
Based on #41 without any source change in A, Directory or File.
FileManager delegates its read tracking hooks to `a.installers.FileReadTracking`, a subclass of `a.base.Installer`. The installer installs built-in properties for existing file bindings on first read-scope entry; temporary __getattr__ wrappers install properties for newly realized files and temporary File.read interception records initial and explicit reads. Last scope exit restores the original methods and removes every installed property. Existing cache values and carrier identities remain unchanged.

The benchmark uses a private FM hook with list.append to isolate filesystem interception from O tracking and Tracker collection overhead. It compares unchanged #41, candidate inactive, candidate active, and candidate after restoration, including scope entry and exit. It retains the previously verified isolated O File.load to File.read migration for identical pinned O.

Class-level same-name collisions still incur dispatch while tracking. The existing namespace private cache metadata is used deliberately by this experimental same-library instrumentation; the approved Installer interface is the only new source-specific API; no persistent cache is introduced. Transition races with concurrent cold reads, subclass/class attribute collisions, and full Tracker concurrency need production review; the experiment does not establish them as solved. Native Core suite currently has an unrelated baseline failure in test_annotation_matches (Resource[int]). 
