# Dictionary and set raw table ownership

The dictionary and set slot visitors enumerate their table words as
owned slots. A fresh or privately kept table is not a second
published owner. Publishing it to one managed object sets its unique
backing owner; replacing a live table additionally retires the
previous table's map entry. The same allocation-inventory theorem
proves all other owners' backing relationships unchanged.

The source check accounts for all non-null publications of the
dictionary entries pointer and set entries pointer, including
growth, clear, bulk replacement and dictionary adoption of kept
private storage. On the successful kept-table route the caller
returns without dropping its transferred words. The actual native
test grows and copies two dictionaries and two sets, observes 768
distinct owned words even with repeated shared children, and
proves the child survives until its last dictionary owner is
cleared, then retires exactly once.

The theorem is conditional on the allocator's fresh/private-storage
admission and the actual guarded publication. It does not equate
a private temporary containing counted references with an unowned
object, or claim a complete proof of all dictionary or set operations.

## Shared and single-piece tables

The current dictionary allocator (see `dict_tables_source.py`) publishes
one allocation for the index array, generation and entries. The entries
pointer is an interior address, not an allocation identity. The normalized
GC footprint now represents each entry word as
`At(backing, entries_at(capacity) + dictionary_offset(i))`, with the
index allocation as the backing identity. The source layout theorem gives
the bounds for both words of each entry; distinct ordinal addresses
remain distinct after adding the common offset.

An empty dictionary borrowing the shared table has no owned table words
and does not acquire ownership of that static backing. Its tombstone
still occupies two physical visitor positions. The actual stable-slot
geometry and ordinal scan-cost theorem use these separate cases. This
prevents treating all empty dictionaries as owners of one allocation,
or treating the interior entries pointer as separately freeable.

For stable completed scans, if N objects have S physical ordinal
positions (including holes), at most N + S/128 slice calls are required,
expressed as the integer inequality `128*calls <= S + 128*N`. This is
a scan-work bound, not an elapsed pause bound: rescans, shape changes,
extension callbacks, synchronization and disposal are separate.
The current normalized dictionary/source-layout and cost certificate was
independently rechecked. The newer dictionary runtime itself still needs
a corresponding native validation before claiming end-to-end coverage.
