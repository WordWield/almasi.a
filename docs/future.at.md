# Future: independent MCP resource reads

**Status: deferred cross-library design, not an implemented protocol contract.** Updates the earlier at proposal to the implemented Core API. The old official Python MCP SDK adaptation is obsolete; it is not a requirement for the current Almasi MCP implementation.

The necessary distinction is resource identity versus reading coordinates. A Stream has one observed identity and independent byte positions; a Log also offers timestamp-based reads. Resource itself has no read method. The data owner defines the read arguments. A read coordinate must not become a separate observed identity simply to move a reader's cursor.

Core's implemented contracts are [Resources](architecture.resources.md): Stream.read(position=None, length=None), and Log.read(..., since=...). The optional common wire parameter at was a design proposal, not an approved replacement for these APIs. Do not introduce a universal read(at=None), Writable, or ComputedResource compatibility layer in Core.

MCP and Web must verify their actual resource read/serialization contracts, ordinary read compatibility, independent reader coordinates without shared mutable cursors, stable URI subscription identity, retained-history errors, limits, and cleanup before adopting an extension. The exact wire shape, browser caching policy, computed value ownership and replay policy remain open. No new protocol fields or APIs are authorized by this document.
