# Named View sources

## Objective

Implement the owner-approved View.add(item, name) / View.remove(name) in Core only, using the current Resource, Stream and weak-reference retirement. Preserve directory inheritance, filtering, revision reuse and independent observers.

## Roadmap

1. Implement the approved View extension, document the contract and add native regression tests in one PR. Source and tests committed; compare against master verified: lib/view.py +76/-13 (net +63). Published as PR #117.
2. Verify the final PR revision in native CI; record evidence and remaining limitations. Initial CI passed all 335 methods on Python 3.11 and 3.13, plus container integration. Automatic review identified a source-identity collision in the revision tuple. Owner approved the one-line fix and fresh CI before merge, without additional Codex review. CI 53261569963 passed the fork regression but failed the pre-existing native watcher test on both Python versions at its first.empty() assertion. CI 53261925352 passed that modified test but failed TestStreamResource._read_modes on both versions while expecting REMOVED. Restore the unrelated resource test to master. Correct the newly added fork regression fixture to release its source before its temporary library is destroyed; verify the hypothesis in final CI. No further production changes.

The owner authorized the compact candidate diff and requested implementation on 2027-01-01. No App production changes are authorized. Owner subsequently authorized merge after successful final CI.

Diagnostic CI 53264537969 confirms stale CHANGED batches in both subscriber queues before release on both Python versions. Correct the two known tests' one-event-per-write assumptions against the documented Resource contract in a single revision; remove temporary tracing and verify native CI. No FileManager, DataManager, Resource or View changes in this cycle.
