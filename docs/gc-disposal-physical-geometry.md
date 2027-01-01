# Physical clear-slot geometry and closing

The clear-list proof previously took physical slot freshness and
closing as separately supplied witnesses. The new address construction
uses the same actual Reads roster as marking, retains role-one pointer
addresses (including empty slots), and folds them into the set of
cleared words. Per-roster uniqueness and absence from the old clear
set imply that each newly visited owned word is fresh. Distinct child
identities are not required: separate slots may each own the same
object, and both must be counted and cleared.

Closing is also constructed from the same Reads, together with the
role/address geometry for each physical slot. The observed pointer
word and null/tagged status come from Reads. Base/borrowed, clearing
and type facts determine the terminal action and the ordered base
list. This excludes treating addressless foreign edge visits as
writable slots.

The remaining global proof must supply disjoint physical addresses
across the entire actual batch and actual per-role owner and
storage observations. The native core-container witness checks the
whole and sliced traversal and separately checks the seven physical
owned words in list, tuple, dict and set do not overlap, even when
different containers hold the same child. It then checks the
same real reclamation verdict. That sample is not a proof of every
layout, allocation or mutation.
