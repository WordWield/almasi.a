# Deferred Stream retirement

Objective: implement the owner-approved Thread.defer and DataManager retirement diff, without redesigning Thread/Future.

- [x] Implement and document the approved callback contract and use it for weakref and closed-loop retirement; add native regression assertions and adapt immediate cleanup assertions to the new asynchronous contract.
- [ ] Verify native Core CI for the candidate, preserving synchronous Resource membership and finite reads.

Base: dd65618a1e5248e8c8cad7b981bceebe3426e3b5.
