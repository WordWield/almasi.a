# Streaming implementation findings

- The working branch has only design/counter changes relative to its merge base, but is behind master by 18 commits. The first implementation uses the current master tree and retains the streaming branch's documentation and history, avoiding reversal of unrelated changes.
- The old Stream is a File subclass; Directory, Streams plugin, FileReadTracking, Log, and existing tests depend on that relationship. File retains physical storage and raw independent iterators; Stream has no file identity.
- The existing FileManager emits changes on a separate native loop. Until the observation migration, file iterators transfer notifications to their own event loop via its native thread-safe scheduling, not by adding synchronization to Stream.
- No implementation or tests verified yet.
