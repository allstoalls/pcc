"""The functions of ``_heapq``, which CPython writes in C (_heapqmodule.c).

The comments of heapq.py explain the algorithms. Comparisons use ``<`` only,
and a comparison that changes the length of the heap is an error.
"""
from __future__ import annotations

from pcc.extern import c_obj, c_str, extern

_publish_builtin: "extern" = extern("py_builtin_function_publish_in", (c_obj, c_str, c_str, c_str), c_obj)

__all__ = [
    "heapify", "heapify_max", "heappop", "heappop_max", "heappush", "heappush_max", "heappushpop",
    "heappushpop_max", "heapreplace", "heapreplace_max",
]

__about__ = """Heap queues

[explanation by François Pinard]

Heaps are arrays for which a[k] <= a[2*k+1] and a[k] <= a[2*k+2] for
all k, counting elements from 0.  For the sake of comparison,
non-existing elements are considered to be infinite.  The interesting
property of a heap is that a[0] is always its smallest element.

The strange invariant above is meant to be an efficient memory
representation for a tournament.  The numbers below are 'k', not a[k]:

                                   0

                  1                                 2

          3               4                5               6

      7       8       9       10      11      12      13      14

    15 16   17 18   19 20   21 22   23 24   25 26   27 28   29 30


In the tree above, each cell 'k' is topping '2*k+1' and '2*k+2'.  In
a usual binary tournament we see in sports, each cell is the winner
over the two cells it tops, and we can trace the winner down the tree
to see all opponents s/he had.  However, in many computer applications
of such tournaments, we do not need to trace the history of a winner.
To be more memory efficient, when a winner is promoted, we try to
replace it by something else at a lower level, and the rule becomes
that a cell and the two cells it tops contain three different items,
but the top cell "wins" over the two topped cells.

If this heap invariant is protected at all time, index 0 is clearly
the overall winner.  The simplest algorithmic way to remove it and
find the "next" winner is to move some loser (let's say cell 30 in the
diagram above) into the 0 position, and then percolate this new 0 down
the tree, exchanging values, until the invariant is re-established.
This is clearly logarithmic on the total number of items in the tree.
By iterating over all items, you get an O(n ln n) sort.

A nice feature of this sort is that you can efficiently insert new
items while the sort is going on, provided that the inserted items are
not "better" than the last 0'th element you extracted.  This is
especially useful in simulation contexts, where the tree holds all
incoming events, and the "win" condition means the smallest scheduled
time.  When an event schedule other events for execution, they are
scheduled into the future, so they can easily go into the heap.  So, a
heap is a good structure for implementing schedulers (this is what I
used for my MIDI sequencer :-).

Various structures for implementing schedulers have been extensively
studied, and heaps are good for this, as they are reasonably speedy,
the speed is almost constant, and the worst case is not much different
than the average case.  However, there are other representations which
are more efficient overall, yet the worst cases might be terrible.

Heaps are also very useful in big disk sorts.  You most probably all
know that a big sort implies producing "runs" (which are pre-sorted
sequences, which size is usually related to the amount of CPU memory),
followed by a merging passes for these runs, which merging is often
very cleverly organised[1].  It is very important that the initial
sort produces the longest runs possible.  Tournaments are a good way
to that.  If, using all the memory available to hold a tournament, you
replace and percolate items that happen to fit the current run, you'll
produce runs which are twice the size of the memory for random input,
and much better for input fuzzily ordered.

Moreover, if you output the 0'th item on disk and get an input which
may not fit in the current tournament (because the value "wins" over
the last output value), it cannot fit in the heap, so the size of the
heap decreases.  The freed memory could be cleverly reused immediately
for progressively building a second heap, which grows at exactly the
same rate the first heap is melting.  When the first heap completely
vanishes, you switch heaps and start a new run.  Clever and quite
effective!

In a word, heaps are useful memory structures to know.  I use them in
a few applications, and I think it is good to keep a 'heap' module
around. :-)

--------------------
[1] The disk balancing algorithms which are current, nowadays, are
more annoying than clever, and this is a consequence of the seeking
capabilities of the disks.  On devices which cannot seek, like big
tape drives, the story was quite different, and one had to be very
clever to ensure (far in advance) that each tape movement will be the
most effective possible (that is, will best participate at
"progressing" the merge).  Some tapes were even able to read
backwards, and this was also used to avoid the rewinding time.
Believe me, real good tape sorts were quite spectacular to watch!
From all times, sorting has always been a Great Art! :-)
"""


def _refuse(name, heap, position):
    raise TypeError(name + "() argument " + position + "must be list, not "
                    + ("None" if heap is None else type(heap).__name__))


def _resized():
    raise RuntimeError("list changed size during iteration")


def _siftdown(heap, startpos, pos):
    """Move the item at ``pos`` towards ``startpos`` until its parent may stay."""
    size = len(heap)
    newitem = heap[pos]
    while pos > startpos:
        parentpos = (pos - 1) >> 1
        parent = heap[parentpos]
        moves = newitem < parent
        if len(heap) != size:
            _resized()
        if not moves:
            break
        # A comparison may have stored something else at either place.
        heap[pos], heap[parentpos] = heap[parentpos], heap[pos]
        pos = parentpos


def _siftup(heap, pos):
    """Let the item at ``pos`` sink to a leaf, then rise to its place."""
    size = len(heap)
    startpos = pos
    limit = size >> 1
    while pos < limit:
        childpos = 2 * pos + 1
        if childpos + 1 < size:
            stays = heap[childpos] < heap[childpos + 1]
            if len(heap) != size:
                _resized()
            if not stays:
                childpos += 1
        heap[pos], heap[childpos] = heap[childpos], heap[pos]
        pos = childpos
    _siftdown(heap, startpos, pos)


def heappush(heap, item, /):
    """Push item onto heap, maintaining the heap invariant."""
    if not isinstance(heap, list):
        _refuse("heappush", heap, "1 ")
    heap.append(item)
    _siftdown(heap, 0, len(heap) - 1)


def heappop(heap, /):
    """Pop the smallest item off the heap, maintaining the heap invariant."""
    if not isinstance(heap, list):
        _refuse("heappop", heap, "")
    if not heap:
        raise IndexError("index out of range")
    last = heap.pop()
    if not heap:
        return last
    first = heap[0]
    heap[0] = last
    _siftup(heap, 0)
    return first


def heapreplace(heap, item, /):
    """Pop and return the current smallest value, and add the new item.

    This is more efficient than heappop() followed by heappush(), and can be
    more appropriate when using a fixed-size heap.  Note that the value
    returned may be larger than item!  That constrains reasonable uses of
    this routine unless written as part of a conditional replacement:

        if item > heap[0]:
            item = heapreplace(heap, item)"""
    if not isinstance(heap, list):
        _refuse("heapreplace", heap, "1 ")
    if not heap:
        raise IndexError("index out of range")
    first = heap[0]
    heap[0] = item
    _siftup(heap, 0)
    return first


def heappushpop(heap, item, /):
    """Push item on the heap, then pop and return the smallest item from the heap.

    The combined action runs more efficiently than heappush() followed by
    a separate call to heappop()."""
    if not isinstance(heap, list):
        _refuse("heappushpop", heap, "1 ")
    if not heap:
        return item
    first = heap[0]
    if not first < item:
        return item
    if not heap:
        raise IndexError("index out of range")
    first = heap[0]
    heap[0] = item
    _siftup(heap, 0)
    return first


def heapify(heap, /):
    """Transform list into a heap, in-place, in O(len(heap)) time."""
    if not isinstance(heap, list):
        _refuse("heapify", heap, "")
    pos = len(heap) >> 1
    while pos > 0:
        pos -= 1
        _siftup(heap, pos)


def _siftdown_max(heap, startpos, pos):
    """Move the item at ``pos`` towards ``startpos`` until its parent may stay."""
    size = len(heap)
    newitem = heap[pos]
    while pos > startpos:
        parentpos = (pos - 1) >> 1
        parent = heap[parentpos]
        moves = parent < newitem
        if len(heap) != size:
            _resized()
        if not moves:
            break
        # A comparison may have stored something else at either place.
        heap[pos], heap[parentpos] = heap[parentpos], heap[pos]
        pos = parentpos


def _siftup_max(heap, pos):
    """Let the item at ``pos`` sink to a leaf, then rise to its place."""
    size = len(heap)
    startpos = pos
    limit = size >> 1
    while pos < limit:
        childpos = 2 * pos + 1
        if childpos + 1 < size:
            stays = heap[childpos + 1] < heap[childpos]
            if len(heap) != size:
                _resized()
            if not stays:
                childpos += 1
        heap[pos], heap[childpos] = heap[childpos], heap[pos]
        pos = childpos
    _siftdown_max(heap, startpos, pos)


def heappush_max(heap, item, /):
    """Push item onto max heap, maintaining the heap invariant."""
    if not isinstance(heap, list):
        _refuse("heappush_max", heap, "1 ")
    heap.append(item)
    _siftdown_max(heap, 0, len(heap) - 1)


def heappop_max(heap, /):
    """Maxheap variant of heappop."""
    if not isinstance(heap, list):
        _refuse("heappop_max", heap, "")
    if not heap:
        raise IndexError("index out of range")
    last = heap.pop()
    if not heap:
        return last
    first = heap[0]
    heap[0] = last
    _siftup_max(heap, 0)
    return first


def heapreplace_max(heap, item, /):
    """Maxheap variant of heapreplace."""
    if not isinstance(heap, list):
        _refuse("heapreplace_max", heap, "1 ")
    if not heap:
        raise IndexError("index out of range")
    first = heap[0]
    heap[0] = item
    _siftup_max(heap, 0)
    return first


def heappushpop_max(heap, item, /):
    """Maxheap variant of heappushpop.

    The combined action runs more efficiently than heappush_max()
    followed by a separate call to heappop_max()."""
    if not isinstance(heap, list):
        _refuse("heappushpop_max", heap, "1 ")
    if not heap:
        return item
    first = heap[0]
    if not item < first:
        return item
    if not heap:
        raise IndexError("index out of range")
    first = heap[0]
    heap[0] = item
    _siftup_max(heap, 0)
    return first


def heapify_max(heap, /):
    """Maxheap variant of heapify."""
    if not isinstance(heap, list):
        _refuse("heapify_max", heap, "")
    pos = len(heap) >> 1
    while pos > 0:
        pos -= 1
        _siftup_max(heap, pos)


_publish_builtin(heappush, "_heapq", "heappush", "_heapq.heappush")
_publish_builtin(heappop, "_heapq", "heappop", "_heapq.heappop")
_publish_builtin(heapreplace, "_heapq", "heapreplace", "_heapq.heapreplace")
_publish_builtin(heappushpop, "_heapq", "heappushpop", "_heapq.heappushpop")
_publish_builtin(heapify, "_heapq", "heapify", "_heapq.heapify")
_publish_builtin(heappush_max, "_heapq", "heappush_max", "_heapq.heappush_max")
_publish_builtin(heappop_max, "_heapq", "heappop_max", "_heapq.heappop_max")
_publish_builtin(heapreplace_max, "_heapq", "heapreplace_max", "_heapq.heapreplace_max")
_publish_builtin(heappushpop_max, "_heapq", "heappushpop_max", "_heapq.heappushpop_max")
_publish_builtin(heapify_max, "_heapq", "heapify_max", "_heapq.heapify_max")
