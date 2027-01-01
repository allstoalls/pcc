# Physical filtered candidates enter the hold loops

The original whole-hold proof used the array being above the marking
layout's limit to exclude aliasing a node. Once the array is allocated
before marking that is not the right boundary. It is sufficient that
the candidate array is not a node in the materialized index. The
node identity and original owner word then survive array writes.

The filtered branch uses the exact pointer compaction theorem.
Each retained node is from the original selected roster. The compaction
changes only its private raw array, preserving the node's owner and
state words and each object's header count. From those observations
the proof constructs the initial memory frame for the actual flag/hold
loops and supplies their physical Row. The resulting count function
is raised exactly as the source's hold loop specifies.

This is the stable-view composition: the observed post-mark graph,
node index, source rows, owner pointers, object header/state words and
private-array separation are explicit physical witnesses. The
actual keep predicate comes from the retained export mark scan; the
previous source-bound filter theorem establishes its membership.
The proof does not assert the complete physical witnesses for all
runtime paths or all callback ownership transitions.
