# Native class and ordinary instance GC ownership roles

The production visitor's class and instance dispatch, the ordinary
class constructor and deallocation routines, instance allocation and
terminal deallocation, reserved/payload owner slot functions and actual
metaclass retirement transaction are source-bound. The proof uses
their exact ABI and external slot-owner bindings.

For a class, the ordinal intervals are bases (role 2, counted ownership),
MRO (role 3, derived borrowed metadata), methods (role 3), cached
finalizer (role 3), attribute dictionary (role 1 counted) and metaclass
(role 1 counted, retired through the graph-owned transaction).
An absent raw array supplies no slot even though its ordinal count
remains. Class role-2 bases are released by ordinary class deallocation;
the MRO and methods buffers are freed as raw storage instead of
decrementing their derived targets. The proof checks those classifications
and exact offsets for every ordinal within the bound. It does not
independently establish every namespace/cache mutation contract.

For the ordinary valid, non-overflowing native instance layout, counting
from the exact source allocation size yields the declared fields, one
reserved backing owner and zero or one appended builtin payload owner.
The proof derives count equality from division and shows that every
physical field ordinal belongs to precisely one of the declared range,
reserved owner or optional appended payload position, with the
separately counted class reference first. The actual terminal
deallocator releases the declared fields, reserved backing owner and
existing payload; it releases its class last, after it no longer needs
the layout. Resurrected objects and arbitrary extension layouts obey
separate contracts; malformed/clamped/overflowing class descriptors and
arbitrary reentrant mutation are not admitted by this proof.

The kernel checked 454 declarations, independent recheck 478. Seven
source and negative-control tests passed. The exact Linux owned-runtime
archive SHA-256
`f7101e8b7a3a0e887b59225489b118c5af9a08f91763c28d61fe6812fc91cb55`
was used in a native witness: actual derived class (one base, three MRO
entries), one declared field and two physical field positions, full and
bounded visitors matched exact slot addresses and roles. Releasing both
external class owners preserved the rooted instance and its
base/class path, then the exact GC reclaimed its self-cycle when its
root was dropped. A second actual bytes-subclass layout verified the
distinct appended owner slot, and the real counted store increased the
payload reference count by exactly one; instance teardown returned
that count exactly once. These are scoped class/instance proofs, not
unqualified whole-GC verification.
