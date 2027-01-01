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
