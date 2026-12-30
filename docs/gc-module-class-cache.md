# Canonical module class publication

Runtime module classification must agree on the same builtin class, not on
its name. After the namespace registry repair, the distinct class cache
still initialized by a plain load and plain store. Two cold callers could
construct different immortal classes and each return its own candidate.
That also left unused module classes in the runtime class roster.

The cache now follows the builtin exception-class publication pattern.
Class construction returns a completed immortal, untracked class. Before
the publication helper can safepoint, the caller registers the unpublished
candidate in a one-slot frame. Strong acquire/release CAS transfers one
owner into the permanent cache if it was empty. On failure the candidate
has never been published, so remove its immortal flag while the registered
owner is still present and release that slot normally. The class deallocator
removes its roster entry. The winner is not changed or released. Return
only the acquire-loaded canonical class, not the candidate. Each of the
fourteen other direct cache readers now uses an inline acquire load.
The field read does not introduce an extra call or safepoint.

The source extractor binds the actual candidate constructor/retirement,
publication, cache/frame declaration and all direct cache readers. The
proof establishes first-winner identity, no reset, one transferred versus
released owner and the losing candidate's flag transition. It assumes
ordinary successful class construction, one private candidate owner, the
runtime class-roster and root-store contracts and the atomic primitives.
It neither proves all class semantics nor replaces the global GC proof.
The existing instance payload proof source pin and actual-body reflection
tests follow the changed cache read protocol.

## Original Linux x86-64

Parent `fdd3bd8ff0856748bbb97ce6650d0d265264294d`. Baseline threaded
atomic archive SHA-256
`2cb373789373f3db09917c28201a1ae2cafe449cd9c9267457d0203ebdd39256`;
rebuilt candidate
`c21c9415c212e5f0368a7ff7fa8d885938d7e912d2b3f8cc6de1cbd8ce8f579d`.

Eight real threads concurrently request the initially cold class. The
baseline compares returned address words only, without dereferencing
a losing pointer. In ten runs, seven had divergent identities, and the
class roster contained four or eight module classes instead of one.
The other three happened to have one identity and one roster entry.
Baseline roster-control ELF SHA-256:
`2b303c191ad2a7fdf3fda172e830be0ba4588187cc2b0142bfe786043e112122`.

The candidate passed twenty runs (ten at provenance probe 0 and ten at
probe 2): one identity and exactly one module class in the roster after
joining the workers, full GC, constructing and checking a module instance,
and another full GC. Candidate ELF SHA-256:
`2368e2c40e9b59013ab6949e608223a051f074c9652cefdb421e093745c8bfbc`.
The three existing module namespace/registry native controls also passed.

The project checker accepted 54 declarations including dependencies;
the independent checker accepted 58. Certificate SHA-256:
`9f7be71dde68024a993f3d6d39597272237e41e645cbd9082e3704a4ad9cf4d0`.
25 class-cache and instance payload source/proof/model regressions and 29
reflection ownership/model tests passed.
An additional 110 source-bound import, class-check, attribute load/store,
and module namespace proof regressions passed.
