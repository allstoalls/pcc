# First publication of the private module namespace registry

The module namespace scanner and field-ownership proof require a stable
registry owner. Previously two cold callers could each create a registry or
namespace dictionary, replace the earlier dictionary, and return different
identities for the same exact name. A name-cache entry could also retain the
address of a replaced namespace. The identity failure does not require
accessing a stale object.

The first registry cache publication now uses an acquire/release mutex
publication and a recheck inside that mutex. An unpublished dictionary has
one registered frame owner. Before a successful first publication, register
the physical global pointer slot as a GC root; transfer that owner to the
published slot and clear the local candidate. Subsequent callers acquire-load
the unchanged pointer. No dictionary allocation or candidate drop occurs
inside the publication mutex. A losing candidate is dropped after unlocking;
failed root registration does not publish a cache.

Within that exact dictionary, the rooted setdefault transaction chooses one
namespace per exact string name, rather than replacing a previously published
namespace. The existing namespace is never removed by this private registry.
The lookup reference is retained through name-cache CAS; the permanent
registry owner persists when the temporary result is dropped. This also
applies when a name exceeds the name-cache length limit.

The extractor pins the actual cache, mutex, lookup/insert, name-entry,
dict probe and insertion retry, and root registration functions, declarations
and private registry consumers. The proof checks the first-publication gate,
one-owner transfer and loser release, existing-entry preservation, stale
insert rejection and retained-result/borrowed-result accounting. It is
conditional on valid exact-dictionary and exact-string objects, the serialized
transaction, valid root/frame registry structures and their synchronization.
It is not a general memory-model or dictionary refinement proof, nor does it
close the distinct runtime module-class cache publication or the entire GC.

## Original Linux x86-64 verification

Parent `8429d61f3b7040a79e6355b0927b347d2fdf7769`.
Baseline threaded runtime archive SHA-256:
`5049fbac81192dd917197d7ea2d8b77479d6a2c1f6a20f495f151c7bc2dde05d`.
Rebuilt candidate archive SHA-256:
`2cb373789373f3db09917c28201a1ae2cafe449cd9c9267457d0203ebdd39256`.

Eight actual threads each request the same 64 cold namespace names, half
short and half beyond the name-cache limit. The baseline control compares
address words only; five runs yielded 52, 34, 53, 58, and 33 divergent
names. It does not dereference a replaced candidate. With the repaired
runtime, five runs each at provenance probe 0 and 2 (ten runs total)
returned one identity for every name. The same namespace identity and
its marker value survived explicit full GC for all 64 names in each run.
Both existing native namespace ownership and reimport controls passed.

The project checker accepted 431 declarations including dependencies;
the independent checker accepted 446. Certificate SHA-256:
`c5569fb7590ff37dd27b709f2a80b473dac56d61659c96bf89ef3d7b45099629`.
34 source/proof/model and related ownership regressions passed; three native
tests passed. The source mutation checks reject changes to the pinned
publication, retention, root-registration and insertion protocols.
Two additional manual-return-ownership source controls passed.
Baseline address-only ELF SHA-256:
`69b486da4396b29139b7a4563e6cbee3a417c251f289a54d4b19518a58f52769`.
Candidate registry ELF SHA-256:
`9df6945c2fe331107c1a50b64acc30d30ce429df2568dcee859f0e5b20826a3f`.
