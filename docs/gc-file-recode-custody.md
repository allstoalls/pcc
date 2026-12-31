# Native FILE to linked text-layer custody

A native text FILE may be reconfigured to a codec implemented by the linked
`_io.TextIOWrapper`. Constructing that wrapper invokes arbitrary codec
callbacks. The original lower, native stream address, and metadata therefore
cannot be assumed current after the maker returns.

## Ownership and publication

The native parent obtains an owned reference to the original lower and keeps
it independently of the maker's argument tuple. Under the graph lease it
records the original stream, checks the original metadata, the exact lower
edge, and the open native chain. The linked maker runs outside this lease.
Its prospective TextIOWrapper is marked as having a native close owner
before any constructor or codec callback; its ordinary destructor does not
close the shared native lower. This does not change ordinary independently
created TextIOWrapper destructor behavior.

The publication lease checks the same metadata, open parent, exact stream
and lower, and open native chain. On success the native parent replaces the
lower edge, clears its raw stream, and switches the dispatch bit together.
The local reference ensures replacing the old lower cannot run its terminal
callback while the lease is held. Upon rejection the candidate is discarded
and the original state remains with the winning detach, close or
reconfiguration. Actual old-lower and candidate reference releases occur
outside the lease.

For a native parent, close now uses the same graph transaction to choose
native versus linked dispatch, claim the parent closed, and retain the
exact lower before releasing the lease. A published linked wrapper is
closed explicitly by this native parent; its own destructor must not acquire
another independent close right. Direct foreign objects still dispatch their
ordinary close. The same native parent cannot successfully claim close twice.

## Formal boundary

`extract_file_recode_custody.py` binds the actual native reconfiguration,
lower publication/detach, close and shared-field retaining store bodies,
and the private linked maker and its destructor/close/initialization. The
model checks identity/metadata/open-chain admission, loss of the
publication race, preservation of ownership on discard, and the single
logical retirement ticket across arbitrary finite sequences of modeled
custody transitions. The existing FILE retirement projection has been
updated to reflect the native linked-close claim.

The private maker must be the project's linked `_recode_text`; arbitrary
replacement of a private library function is not assumed to obey its
contract. This does not prove arbitrary simultaneous user I/O, decoder
mutations, or resource retirement from an unreachable upper alias into an
active lower borrower. The latter requires a separate resource-borrow
contract. The graph lease here is not held across user codec calls or
foreign close. No new stopped-world scanning is introduced.

## Regression

An exact-source host descriptor model forces detach or close inside the
maker, or accepts the uncontended maker. The old native program also
reproduces the detach case by registering a codec search callback and
calling detach from the callback. The old reconfigure returned success,
erased detached custody, and installed an obsolete wrapper; the native
regression requires rejection, an unusable detached parent, and a still
usable returned lower with intact bytes. It also exercises close during
the callback, a nested successful recode that must retain its winning wrapper
when the outer construction loses, and ordinary successful linked encoding
and closure.

The [linked active-I/O retirement contract](gc-file-linked-active-io.md)
extends the GC-only path to defer the private linked wrapper's flush and
close when its native lower has an admitted operation. It does not
replace the inactive/explicit custody contract documented here.
