# File descriptor experiment

Review-only stacked PR on #41. No production tracking contract is changed or approved here.

- Keep existing native namespace values, carriers and invalidation. Install a data descriptor on the actual namespace class when a file is first realized. Directory attributes with names that never occur as file attributes retain native lookup.
- The shared class descriptor uses the receiving instance's existing cache and carrier, including inherited root resolution. Same-named directories are not recorded but will pay descriptor dispatch once that name is installed on the shared class.
- The private recording callable is set directly by the benchmark to list.append. This is not Tracker integration, does not collect explicit File.read calls, and does not implement execution-context isolation. No new consumer API is proposed.
- Test initial and warm reads, cached null/identity, matching names across instances, root bindings and invalidation. Benchmark native #41 versus descriptor and descriptor + append, three alternating rounds with identical pinned O on the self-hosted runner. The same isolated O checkout receives the previous File.load to File.read adaptation. No O repository changes.
- Class-wide descriptor installation affects class lookup and cache specialization. This is an experimental limitation, not a proposed permanent design.
