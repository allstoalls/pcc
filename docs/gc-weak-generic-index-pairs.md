# Generic weak directory key/value association

A weak target directory bucket or reverse index uses the generic
16-byte key/node table, not the managed-pointer set's 8-byte key-only
table. Both use the same zero-terminated linear probe and cyclic
backshift condition. The generic removal saves the original node,
copies **both** words on every selected move, clears both at the final
hole, and decrements both count and used. The generic rehash also
copies both words to each private destination.

The new extractor pins the actual generic find, insertion, remove,
rehash, publication/release and weak directory ownership operations,
in addition to the earlier source bindings. The mathematical finite
key scan is reused under the graph lease; its old managed-pointer
source digest is not substituted for the generic table's digest.

The new pair theorem establishes that an arbitrary finite sequence of
admitted backshift copies preserves a pointwise key-to-node association,
including a zero value for the empty key. Returning the saved initial
hole's value gives the mapping of the removed key. Composing this with
the finite nonfull-table survivor lookup theorem establishes that
each surviving original key can still be looked up and that the new
destination holds its original value. The paired private insertion
and rehash fold preserve that same relationship under the admitted
vacancy/destination correspondence. Direct replacement of an existing
target head needs no insertion and changes only that value word.

The weak-directory publication wrapper has a distinct entry custody
cut: unsuccessful allocation creates no ticket; if reverse insertion
fails, the private candidate is freed directly; if reverse insertion
has committed and target-head insertion fails, retirement frees through
the reverse index. Successful publication leaves one reverse-owned
entry instead. The source-bound case theorem conserves this ticket.
The actual wrapper failure tests exercise each branch and the
nonallocating replacement at a pre-existing target head.

Scope: stable graph ownership, nonfull power-of-two geometry, valid
arithmetic and pointer/identity correspondence, the exact initial key
and node map, valid reciprocal bucket links, and distinct live reverse
rows remain premises. In particular the ticket projection does not
derive the whole reciprocal-list geometry or prove that every
untrusted raw pointer is an admitted row. No production runtime
change or performance claim is made.

## Original Linux x86-64 evidence

Exact rebuilt runtime/compiler source: `1e45c4fa7e505c049d647ac40a8a866ccd017bcc`;
threads and atomic counts enabled. The final combined kernel checked
1,222 declarations in 68 modules, and the independent checker rechecked
1,304 declarations. All 84 directed proof/source/actual-body tests passed.

Native private-index witness: four distinct real aligned keys hashing
to slot 7 in an eight-slot table, each with a distinct value, wrapped
across slots 7, 0, 1 and 2. The witness removes the first, checks the
returned value, survivor key/value slots, cleared last hole and
count/used, grows the table, checks every association and removes every
remaining key. On original Linux the final binary passed 31 executions.
A separate exact-body memory-model mutation omitted only the companion
value copy: every survivor key remained searchable but at least one
association was wrong. The source guard and proof also reject that
mutation. No mutant is run on actual raw runtime memory.

Four previously published pcc0 native weakref tests also passed on
the rebuilt runtime, covering finalizer-created late weakrefs,
resurrection, late-target clearing and terminal custody.

| Artifact | SHA-256 |
| --- | --- |
| Owned runtime archive | `cd9ee2f3972f792185078b9eab317a05d5d2604321aa3fba36c953a9f60ff27f` |
| Final combined certificate | `1182f4fca68444628297706991658550a367ed9ad2e834addf4597684190b2d0` |
| Native witness source | `2586f8b75ec4ce4808e6390679933380309d7e4edf8f2f9aaa152385e4b1acb9` |
| Native witness binary | `5ded9ae7775dcf89424caaaebf5b1d04bb54c55eee6f7a9d6ab41c6e0d1becb8` |

No hosted CI was triggered.
