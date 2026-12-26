# Streaming implementation findings

- The working branch has only design/counter changes relative to its merge base, but is behind master by 18 commits. The first implementation uses the current master tree and retains the streaming branch's documentation and history, avoiding reversal of unrelated changes.
- The old Stream is a File subclass; Directory, Streams plugin, FileReadTracking, Log, and existing tests depend on that relationship. File retains physical storage and raw independent iterators; Stream has no file identity.
- The existing FileManager emits changes on a separate native loop. Until the observation migration, file iterators transfer notifications to their own event loop via its native thread-safe scheduling, not by adding synchronization to Stream.
- No implementation or tests verified yet.

- Stage 1 moves the existing macOS metadata batch and cached append/range handles to File. File iteration uses the new Stream for per-reader notifications, retaining the previous missed-event recheck. Native event-loop scheduling at the old watcher boundary remains until stage 2. The passive Stream contains only a deque, Event and the agreed state/validation. Current production and tests were written by the agent; no native results yet.

- Native suite run 51915728479 passed on both supported Python versions for a38e1cc. The follow-up preserves the bytes-only semantic save of .stream files while File.write remains generic, checks symbolic links before opening a retained append handle, and tests ordinary UTF-8 append/cache invalidation. Follow-up checks and storage performance comparison are pending.
