# Linked continuation roots and dormant cached entries

The stopped-world root marker walks the continuation list and visits
a node only when its frame map is nonnull. A thread-local cached node
remains linked but is dormant: unregister clears the map before its
slots/count, then returns the empty descriptor to the private cache.
Reuse is allowed only when the saved capacity fits the validated
positive map count. It initializes slots, count and ownership flag
before publishing the map last. The graph-lock path allocates a
separate initialized descriptor and links it under the list word;
cache drain detaches each empty node before freeing it.

The proof checks these actual source cuts. During cache preparation
the map is absent, so it cannot introduce a partially initialized
root. Withdrawal hides the map before clearing payload words. At the
stable full-view cut, a dormant physical list row constructs a
`Framed` witness with `Unmapped` and an empty root group; an active
row constructs its `MapOf` from the observed signed map word,
validated slot ranges and bounded count. The continuation chain
therefore constructs the required `Frames` and can be used directly
for the waiting-root component of the collector's `Rooted` witness.

The no-overlap premise on the fast cache transition is the existing
stopped-world protocol: the thread-owned cache changes without a poll
and the collector walks the list only when other registered mutators
cannot run. List membership, valid physical slot/map storage and an
actual stable snapshot remain explicit premises. This is not a claim
that concurrent introspection observes an atomic payload update.

Existing source-model tests cover reuse, capacity, the cache bound,
unregistration and draining. The additional trace observes map
publication last and map withdrawal first in the actual source
body. The Linux native cache regression exercises four actual
threads, 4,000 rounds each, and stopped-world reads across reuse and
draining, with no runtime code change.
