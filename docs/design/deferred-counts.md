# Deferred counts: pcc's collector for languages with raw pointers

Some languages let compiled code keep the plain address of an object, or of a byte in the middle of one, in registers and frames without telling the runtime. Go is the first of them in pcc. Their objects live in the same slabs as all others and the one cycle collector sees them. Only the rule for the count differs: **a count holds the references that memory holds, and never those of a frame.**

The files are `pcc/runtime/py/py_deferred_counts.py` (objects, settling) and `pcc/runtime/py/freestanding_gc_deferred_counts.py` (counts, owners, moves, the collector's view). Their docstrings have the words of an object and of a descriptor and the bits of a count.

## What an object is

| Word | Content |
| --- | --- |
| 0 | the count: 40 bits of references, then *listed*, *held*, *watched* |
| 1 | the runtime's tag (described layout) and flags |
| 2 | the address of its descriptor |
| 3 | the number of elements |
| 4… | the elements; the language's pointers point here |

A descriptor is constant data of the program or persistent memory. Its first word is 3, the version. It gives the bytes of an element, how many words at the start of an element its mask is about, two words for the language's own use, and the mask with a bit for each word that holds a pointer.

A pointer is one word and may point to any byte behind the header. `pcc_rt_deferred_owner(address)` finds the object through the allocator's table of spans, and answers null for static data, persistent memory, stacks and freed cells. Code therefore need not know whether a pointer is one to such an object.

## What compiled code does

- **Writing a pointer to memory**: `pcc_rt_deferred_store(slot, address)`. It counts the new one before it takes the old one back. A slot inside one of the language's stacks gets a plain store.
- **Moving and clearing values with pointers**: `pcc_rt_deferred_move(descriptor, target, source, elements)`, whose ranges may overlap, and `pcc_rt_deferred_clear(descriptor, target, elements)`. Where the language's own code moves the bytes, `pcc_rt_deferred_count(descriptor, target, source, first, size)` comes before; a null target has no pointers yet, a null source brings none.
- **A single change**: `pcc_rt_deferred_retain(place, address)` and `pcc_rt_deferred_release(place, address)`, for an atomic exchange for example. The place is asked for because a pointer from an object into itself does not count; it would keep the object forever.
- **Reading pointers, locals, arguments, results**: nothing.
- **Allocating**: `pcc_rt_deferred_alloc(descriptor, elements, clean)`. The object has no reference yet and is *listed*. An object without pointers holds what was in its memory unless `clean` is set.

Memory that outlives a frame without being an object, such as globals and persistent records, counts as memory: its stores use the same functions.

## When memory comes back

An object whose count falls to zero may still be in use by a frame, so it is only listed. The language calls `pcc_rt_deferred_settle(ranges, pairs, cycles)` at a point where it can name all its stacks, typically when `pcc_deferred_allocated` has grown by some amount since the last time.

1. Every word of the given ranges that points into an object marks it *held*. Registers must be in the ranges too, so the caller stores them first.
2. Each listed object is looked at once: held ones stay listed, counted ones leave the list, the others are freed. Freeing takes back the references of their words, which can list more objects; these are looked at in the same pass.
3. With `cycles`, or if the collector asked for a turn, the cycle collector runs. It sees a listed or held object as one with references from outside.

The stack is read conservatively, objects exactly. A word of a stack that looks like a pointer can keep an object too long and never frees one too early.

`pcc_deferred_allocated`, `_freed`, `_objects` and `_objects_freed` count bytes and objects.

## Finalizers, weak pointers, pools

A language that attaches something to an object calls `pcc_rt_deferred_watch(object, 1)` and names a function once with `pcc_rt_deferred_on_notice(function)`. `settle` asks it before a watched object without references goes; any answer but 0 keeps the object listed, so that the language can run a finalizer and let go later. The function allocates nothing and writes nothing that is counted.

A cycle that contains a watched object is not collected. Go's documentation allows that for finalizers; for weak pointers it is a gap.

## Limits

- Counts are not atomic: one thread at a time uses the objects of a process. A thread that waits in the system says so with `pcc_thread_blocking_enter`, or a collection waits for it.
- Objects do not move.
- A forgotten store shows up later and elsewhere, as a freed object that is in use. A language should have a check for its tests that compares every count with the pointers found in all objects.

`tests/python/test_deferred_counts_native.py` has executed witnesses for these rules.
