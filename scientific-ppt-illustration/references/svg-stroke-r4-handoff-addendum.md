# Round 4 handoff addendum: rollback concurrency boundary

This documentation-only addendum qualifies the transaction claims accompanying
`e4348fa9c1a1ef6917c31b4e314c19e9897cba8c`. It changes no implementation or tests.

## Limits

P2: rollback has a time-of-check/time-of-use window between checking a destination
path's device/inode and SHA-256 identity and calling `unlink` on that path. If
another actor replaces the destination after the successful check but before
`unlink`, rollback can delete the replacement. The existing identity/content
checks and exclusive publication do not make that check-and-delete sequence
atomic; concurrent replacement preservation is not guaranteed in this window.

The current tests exercise replacements at controlled publication boundaries.
They do not cover the internal syscall window between the successful rollback
identity check and `unlink`. Passing those tests does not establish protection
against replacement in that interval. No new tests or regression run accompany
this documentation-only correction.

## Next gaps

Design and review a filesystem-level rollback protocol that closes or explicitly
avoids this path check-to-unlink race before claiming atomic preservation of a
concurrent replacement. Add a deterministic race test for the internal syscall
window when that protocol is implemented. The P2 remains open in this slice.
