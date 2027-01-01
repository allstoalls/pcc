# Survivor array capacity and callback suffix

Each original captured row is either empty, consumed by direct
retirement, a validated survivor, or a dropped hold. The two release
lists are disjoint by row outcome. The exact partition counts imply
that their concatenation has at most one entry per original record.
The proof constructs a witness for every subsequent dropped-hold
write: its index is below capacity. The source projection binds the
revalidation's dropped entry to a null candidate row and the actual
two survivor-writing loops. The source-model controls exercise counts
0, 1, 32, 128 with all survivors, all drops, alternating and mixed
outcomes. The Linux mixed validated/dropped native fixture passes.

The actual array allocation is `(count + 1) * 8`. Its signed 64-bit
size is valid if count is strictly below 2^60-1, which is a slightly
stronger bound than the earlier candidate array's. The address-range
proof derives it from the physical extent of each successfully
materialized GC node: 40 bytes, with a separately witnessed sorted
disjoint roster in a 64-bit address space. The native census witness
observes distinct, nonoverlapping node ranges for 64 isolated cycles
and subsequently retires exactly 64; the tracking node size and
source allocation paths are checked. Distinct abstract node IDs
alone do not prove physical byte-range packing. The general runtime
allocation correspondence still has to supply that witness; this
is not an assertion of an unconditional overflow-free runtime
until it does.

These are local allocation and work bounds, not a hard bound on
stop-the-world duration or the cost of the entire collection.
