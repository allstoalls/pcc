# Owned-address uniqueness for core slot traversal

The source-bound ordinal traversal permits at most one owned word
per ordinal. Its complete trace is unique if two distinct admitted
ordinals cannot report the same physical address. The proof applies
to list, tuple, set and dictionary traces, including absent entries.
Dictionary value-before-key ordinals are checked separately from the
entry stride: the two words within an entry differ and the words
of different entries do not overlap. Channel, endpoint, instance
and weak-reference ordinal injection is also checked; base and
borrowed roles do not enter the owned-address list.

The single-backing roster theorem combines local unique offsets with
one physical containing allocation per footprint and distinct
managed owners. For separately allocated backing blocks the allocation
inventory has a unique owner; for inline storage the containing
object is the owner. Thus the global concatenated addresses are
unique if those actual per-object footprint and allocation
observations hold. It does not rely on different child identities.

Source checks bind the ordinal formulas, and the native cross-container
test already in the project observes seven nonoverlapping owned words
in four real list/tuple/dict/set containers, with exact reclamation.
Inline interior pointers require normalization to the owner allocation
rather than treating a raw pointer value as an independent block.
The map/geometry correspondence for every runtime family remains
an explicit acceptance obligation.
