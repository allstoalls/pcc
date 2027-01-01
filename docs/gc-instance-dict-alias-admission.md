# Writable instance dictionary alias and incremental scan admission

The C API `_PyObject_GetDictPtr` can now return the real writable dictionary
slot of an ordinary Python instance. Originally the collector classified
such instances as ordinary field-stripe scans, while a C alias may escape
without using those field transactions. A retained instance does not by
itself make this mutable pointer stable.

The instance-specific `PY_FLAG_INSTANCE_DICT_EXPOSED` bit is published under
the owner container stripe **before** the writable address can escape. A
concurrent visitor tests that bit only **after** acquiring the same stripe.
If set, it returns the stripe, returns a counted scan hold if it took one,
and requests the existing stopped turn without visiting any pointer slots.
The node identity and cursor remain available for that stopped turn. An
ordinary instance with no exposed address keeps its existing concurrent
visitor. An extension object already used the separate extension stopped
route.

The allocation initializes an unexposed instance with zero flags. For a
live instance the exposure bit is persistent; ordinary tracking, generation
and pin/deallocation flag operations preserve unrelated type bits. A raw C
caller must keep the owner live and obey the attached-thread and external
mutation contract. This guard addresses collector admission; it does not
turn arbitrary unsynchronized C writes or all concurrent Python attribute
operations into well-defined transactions.

The source-bound event proof in `gc_instance_dict_alias.py` establishes
that no admitted sequence of publication, escape, scan and completion
overlaps a writable escaped address with an active concurrent visitor.
The post-stripe request proof balances the lock and counted hold, preserves
the cursor and proves a conditional three-phase request bound for stable
exposed and extension nodes. The old pre-alias route is retained as a
smaller projection; the actual scan test uses the new post-lock route for
all declared tags, including publication while the scanner waits for its
stripe. This is not a hard time bound.

On the original Linux x86-64, the same fixture and baseline archive verified
five fresh old runs and five alternating old/new pairs. Before:
`exposure premature=1; ordinary route=-1; exposed route=-1`.
After:
`exposure premature=0; ordinary route=-1; exposed route=-2`.
Every process completed the exact GC and independent cycle reclamation
checks, exit 42. This confirms the actual synchronization route defect
and repair, not a reproduced crash or a throughput improvement.

The baseline runtime source was `5ec29c3c6`, with its verified compiler
receipt (two stdlib provider files from the original build tree must match
that receipt). The candidate differed in two runtime member source files
and the generated ABI flag metadata. Of the 265 archived members, 262
were byte-identical; the other three were the class, incremental collector,
and extension runtime objects. No whole-main or pcc1 rebuild is implied.

- Baseline archive SHA-256: `6d1b1045dbe5adc53eed8af60af82e9ca0a83b0fdc056b3cd2c94ecffc686bac`
- Candidate archive SHA-256: `1c6dc9c5d38a09fec9172a38ff2e24591fc1fb88f7a90a1c4c9213d310a46a54`
- Candidate provenance SHA-256: `2e54bd9232612d5f24dfcfdb0ae94285efb3411037057178cc35c4ee02d979b5`
- Fixture SHA-256: `61225de7c26249bded6279dc16bcf8a6ac15a21d4774b6dbcc19706e3acac9cb`
- Independent proof certificate SHA-256: `31b427c3987ec41c97f5db0b1627d84fea9f024a5eb71756679d544e7cb61686`
