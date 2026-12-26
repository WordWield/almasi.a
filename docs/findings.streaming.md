# Streaming implementation findings

- The working branch has only design/counter changes relative to its merge base, but is behind master by 18 commits. The first implementation uses the current master tree and retains the streaming branch's documentation and history, avoiding reversal of unrelated changes.
- The old Stream is a File subclass; Directory, Streams plugin, FileReadTracking, Log, and existing tests depend on that relationship. File retains physical storage and raw independent iterators; Stream has no file identity.
- The existing FileManager emits changes on a separate native loop. Until the observation migration, file iterators transfer notifications to their own event loop via its native thread-safe scheduling, not by adding synchronization to Stream.
- No implementation or tests verified yet.

- Stage 1 moves the existing macOS metadata batch and cached append/range handles to File. File iteration uses the new Stream for per-reader notifications, retaining the previous missed-event recheck. Native event-loop scheduling at the old watcher boundary remains until stage 2. The passive Stream contains only a deque, Event and the agreed state/validation. Current production and tests were written by the agent; no native results yet.

- Native suite run 51915728479 passed on both supported Python versions for a38e1cc. The follow-up preserves the bytes-only semantic save of .stream files while File.write remains generic, checks symbolic links before opening a retained append handle, and tests ordinary UTF-8 append/cache invalidation. Follow-up checks and storage performance comparison are pending.

- Automatic review confirmed two genuine defects in the first version. Log now reads text normally and recovers the complete prefix only when UTF-8 decoding failed in an incomplete final record; completed corrupt records still fail. File followers use one native readiness Event per iterator, rather than an unbounded Stream of obsolete signals. This preserves coalescing and keeps Stream for actual values. The old cross-thread notification callback now schedules Event.set on the reader loop. No new public API or production class. The source-level Stream integration belongs to stage 2. Regression tests cover both fixes; results pending.

- Supersession (Decisions 27–28): the owner explicitly rejected the retained-handle and file-local iteration approach described above. File now opens handles per operation, exposes append(data), and delegates invalidation to the existing Directory contract. Log writes its text record through File.append; Directory.write is unchanged. Do not restore the rejected machinery. The previous CI result does not verify this revision. The obsolete file iterator tests expose a real integration gap, not a reason to restore File.__aiter__.

- Decision 30 unifies physical writing in File.write; File.append delegates directly to the base File method because Log overrides write for timestamped records. Directory.write delegates without changing its existing signature. EOF uses native append mode. No new production entity or synchronization; native verification is still pending.
