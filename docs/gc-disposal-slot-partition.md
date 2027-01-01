# Disposal reference inventory from observed slots

The stopped mark visitor omits borrowed role 3. The physical clear
visitor clears only role 1. Built-in object traversal supplies roles
1 (owned), 2 (base/type owned through deallocation), or 3 (borrowed).
The address-based C extension adapter likewise uses 1 for owned fields
and 2 for the extension instance's own type. Direct-value extension
traversal supplies no slot address, so the result below deliberately
does not turn those value edges into writable fields.

Starting with the same checked physical `Reads` witness as marking,
`split_from_same_reads` constructs both lists for each object. For
every target, the reference multiplicity in the original list equals
the sum of multiplicities in the owned and base lists. Repeated
references count repeatedly; plain and borrowed slots add neither.

`split_implies_fewer` derives the required base-membership relation
from that multiplicity equation instead of postulating it separately.
If the actual base type is in the deferred-disposal class and
`freed` matches the collector's actual predicate, the derived
`Spares` condition guarantees that a base target is not directly
freed. Finally the outside-source edge list can be constructed by
filtering the complete observed roster, which proves it contains no
edges originating in the batch.

These are source-bound side-condition bridges. They do not yet prove
that the physical inventory has every actual edge or the lower bound
on its header count. Actual type-tag admission, direct-value extension
paths and final disposal-plan construction remain explicit obligations.
The source test verifies the role-producing calls, role assignments,
mark/clear guards and extension adapter. The original Linux class and
instance witness checks whole and sliced traversal, role 1/2/3,
preservation of live classes and eventual reclamation. The newer
extension type-role adapter is checked against source but is not in the
older native archive used by that witness.
