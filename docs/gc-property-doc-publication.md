# Stopped admission for tracked property documentation

A counted hold on a property does not lease its doc slot. The constructor
registers the descriptor before copying its getter's derived documentation
with a retaining private store. The mutable public doc setter uses the
field transaction stripe. Neither is protected by the old property's bare
concurrent visitor (tag 101 is below the user-class stripe threshold).

Use the existing stopped request for property objects, preserving the scan
identity and cursor. This handles both construction and post-publication
mutation without assuming the stripe protects a plain constructor store.
Ordinary lists and dictionaries still use their synchronized concurrent
route. This is a synchronization admission repair, not a claim that a crash
was reproduced or that every GC cost or resource lifecycle is proved.

The source projection binds the actual constructor, doc store and copy, field
transaction, slot visitor, ABI tag and stopped request. The kernel and
independent certificates check the predicate for either flag state and that
both cursors remain unchanged on a request. On Linux x86-64 at
`0781f9b12bfd190b2800677606c6b316b17fb0e1`, the identical native driver
observed `-1` (unlocked completed visit) ten times before and `-2` (needs
stop) thirty times after, with actual worker doc mutation and exact collection
of a two-member property/list cycle and a separate young list cycle. The
ordinary host/property and C-API regression checks passed; native self-hosted
pcc1 property-doc test was not run because no pcc1 image was provisioned.

- Pre-change runtime SHA-256: `be69ab160be83a7d44ff41e7e34bb5ffed587d1932cef2195890d050e37336de`
- Post-change runtime SHA-256: `1201ae9b2d55dba765a6de880f49eb2905d172cfa0ff7385114342e2a036c207`
- Native fixture SHA-256: `9b83db8614549de21a66bff8e1f97ff5907c50e818634935bb2d5b881e579fb8`
- Kernel checked 511 declarations; independent checker 528.
