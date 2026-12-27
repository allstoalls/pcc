"""The items of a deque, for pcc/stdlib/collections.py.

A deque keeps its items in one list that no program sees. Its words are

    0              the place of the first item, a small int
    1              how often the length has changed, a small int
    2 .. first-1   free room, small ints
    first .. end   the items, each with one owner; end is the list's length

so the collector visits, counts and ends it as it does any list. Each entry
is one step for other threads: a transaction under the lock of that list,
whose holder takes no other lock, runs no code of the program and allocates
nothing. An owner that leaves the deque is released after it.
"""

__pcc_runtime_port__ = True

from pcc.extern import c_abi_export, c_int64, c_ptr, c_void, extern
from pcc.runtime.py.py_abi_constants import (
    PYLISTOBJECT_CAPACITY_OFFSET,
    PYLISTOBJECT_ITEMS_OFFSET,
    PYLISTOBJECT_LENGTH_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_TYPE_STR,
)
from pcc.unsafe import (
    cstr,
    free,
    is_tagged_int,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memmove,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    stack_alloc,
    store_i64,
    store_ptr,
    tag_int,
    untag_int,
)

py_list_new = extern("py_list_new", (c_int64,), c_ptr)
pcc_list_lock = extern("pcc_list_lock", (c_ptr,), c_void)
pcc_list_unlock = extern("pcc_list_unlock", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_str_eq = extern("py_str_eq", (c_ptr, c_ptr), c_int64)
pcc_gc_try_init_ptr_locked = extern("pcc_gc_try_init_ptr_locked", (c_ptr, c_ptr), c_int64)
pcc_gc_retain_plan_prepare_locked = extern("pcc_gc_retain_plan_prepare_locked", (c_ptr, c_ptr), c_ptr)
pcc_gc_retain_plan_finish = extern("pcc_gc_retain_plan_finish", (c_ptr,), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)

_ITEMS = 2
_SMALLEST = 12
# As many words as a list may have.
_LARGEST = 134217728

_INDEX_ERROR = 5
_RUNTIME_ERROR = 7
_MEMORY_ERROR = 19


def _raise(kind: int, message) -> None:
    py_raise_owned(py_exc_new(kind, message))


def _first(items) -> int:
    return untag_int(load_ptr(items, 0))


def _count_change(items) -> None:
    store_ptr(items, 8, tag_int(untag_int(load_ptr(items, 8)) + 1))


def _clear_room(items, start: int, stop: int) -> None:
    while start < stop:
        store_ptr(items, start * 8, tag_int(0))
        start = start + 1


def _release_words(words, start: int, stop: int) -> None:
    """End the owners in ``words``, which no list has any more."""
    while start < stop:
        py_decref(load_ptr(words, start * 8))
        start = start + 1


@c_abi_export("py_deque_new")
def py_deque_new():
    core = py_list_new(_SMALLEST)
    if ptr_is_null(core) != 0:
        return null()
    pcc_list_lock(core)
    items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
    store_ptr(items, 0, tag_int(_ITEMS))
    store_ptr(items, 8, tag_int(0))
    store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, _ITEMS)
    pcc_list_unlock(core)
    return core


def _lock_with_room(core, front: int, more: int) -> int:
    """Lock ``core`` with room for ``more`` items before its first or after
    its last item. -1, and no lock, when there is no memory.

    The items move only when at least half their number of words is free
    after that, and the end that asks gets most of these, so that an item is
    moved a few times on average.
    """
    fresh = null()
    fresh_words: int = 0
    while True:
        pcc_list_lock(core)
        items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
        first: int = _first(items)
        end: int = load_i64(core, PYLISTOBJECT_LENGTH_OFFSET)
        capacity: int = load_i64(core, PYLISTOBJECT_CAPACITY_OFFSET)
        room: int = capacity - end
        if front != 0:
            room = first - _ITEMS
        if room >= more:
            if ptr_is_null(fresh) != 0:
                return 0
            # Another thread made the room meanwhile.
            pcc_list_unlock(core)
            free(fresh)
            fresh = null()
            fresh_words = 0
            continue
        size: int = end - first
        spare: int = capacity - _ITEMS - size - more
        target = items
        if spare < size // 2:
            words: int = _SMALLEST + 2 * size + more
            if fresh_words < words:
                pcc_list_unlock(core)
                if ptr_is_null(fresh) == 0:
                    free(fresh)
                if words > _LARGEST:
                    return -1
                fresh = malloc(words * 8)
                if ptr_is_null(fresh) != 0:
                    return -1
                fresh_words = words
                continue
            target = fresh
            spare = fresh_words - _ITEMS - size - more
        start: int = _ITEMS + spare // 4
        if front != 0:
            start = _ITEMS + spare - spare // 4 + more
        memmove(ptr_add(target, start * 8), ptr_add(items, first * 8), size * 8)
        store_ptr(target, 8, load_ptr(items, 8))
        _clear_room(target, _ITEMS, start)
        store_ptr(target, 0, tag_int(start))
        if ptr_eq(target, items) == 0:
            store_ptr(core, PYLISTOBJECT_ITEMS_OFFSET, target)
            store_i64(core, PYLISTOBJECT_CAPACITY_OFFSET, fresh_words)
        store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, start + size)
        if ptr_eq(target, items) != 0:
            if ptr_is_null(fresh) != 0:
                return 0
            pcc_list_unlock(core)
            free(fresh)
        else:
            pcc_list_unlock(core)
            free(items)
        fresh = null()
        fresh_words = 0


@c_abi_export("py_deque_push")
def py_deque_push(core, value, front: int, limit: int) -> None:
    """Put ``value`` before the first or after the last item. When there are
    ``limit`` items, the one at the other end leaves; -1 is no limit."""
    if limit == 0:
        return
    py_incref(value)
    if _lock_with_room(core, front, 1) != 0:
        py_decref(value)
        _raise(_MEMORY_ERROR, null())
        return
    items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
    first: int = _first(items)
    end: int = load_i64(core, PYLISTOBJECT_LENGTH_OFFSET)
    full: int = 1 if limit > 0 and end - first >= limit else 0
    leaving = tag_int(0)
    if front != 0:
        first = first - 1
        store_ptr(items, first * 8, value)
        store_ptr(items, 0, tag_int(first))
        if full != 0:
            leaving = load_ptr(items, (end - 1) * 8)
            store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, end - 1)
    else:
        store_ptr(items, end * 8, value)
        store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, end + 1)
        if full != 0:
            leaving = load_ptr(items, first * 8)
            store_ptr(items, first * 8, tag_int(0))
            store_ptr(items, 0, tag_int(first + 1))
    _count_change(items)
    pcc_list_unlock(core)
    py_decref(leaving)


@c_abi_export("py_deque_pop")
def py_deque_pop(core, front: int):
    """Take the first or the last item with its owner."""
    pcc_list_lock(core)
    items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
    first: int = _first(items)
    end: int = load_i64(core, PYLISTOBJECT_LENGTH_OFFSET)
    if first >= end:
        pcc_list_unlock(core)
        _raise(_INDEX_ERROR, cstr("pop from an empty deque"))
        return null()
    value = null()
    if front != 0:
        value = load_ptr(items, first * 8)
        store_ptr(items, first * 8, tag_int(0))
        store_ptr(items, 0, tag_int(first + 1))
    else:
        value = load_ptr(items, (end - 1) * 8)
        store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, end - 1)
    _count_change(items)
    pcc_list_unlock(core)
    return value


@c_abi_export("py_deque_len")
def py_deque_len(core) -> int:
    pcc_list_lock(core)
    size: int = load_i64(core, PYLISTOBJECT_LENGTH_OFFSET) - _first(load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET))
    pcc_list_unlock(core)
    return size


@c_abi_export("py_deque_changes")
def py_deque_changes(core) -> int:
    pcc_list_lock(core)
    changes: int = untag_int(load_ptr(load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET), 8))
    pcc_list_unlock(core)
    return changes


@c_abi_export("py_deque_search_plain")
def py_deque_search_plain(core, needle, start: int, stop: int, changes: int, count_all: int) -> int:
    """Search a stable range without copying or retaining the whole deque.

    Return the first index (-1 for a miss) or a count. Return -2 before
    any user comparison. The caller then reads one live item at a time.
    All pointer reads stay inside this list transaction.
    """
    pcc_list_lock(core)
    items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
    first: int = _first(items)
    size: int = load_i64(core, PYLISTOBJECT_LENGTH_OFFSET) - first
    if start < 0 or stop > size or changes != untag_int(load_ptr(items, 8)):
        pcc_list_unlock(core)
        return -2
    answer: int = 0 if count_all != 0 else -1
    index: int = start
    while index < stop:
        item = load_ptr(items, (first + index) * 8)
        same: int = ptr_eq(item, needle)
        if same == 0:
            if is_tagged_int(item) == 0 and load_i32(item, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
                answer = -2
                break
            if is_tagged_int(needle) == 0:
                if load_i32(needle, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
                    answer = -2
                    break
                if is_tagged_int(item) == 0:
                    same = py_str_eq(item, needle)
        if same != 0:
            if count_all == 0:
                answer = index
                break
            answer = answer + 1
        index = index + 1
    pcc_list_unlock(core)
    return answer


def _place(core, index) -> int:
    """The word of item ``index``, which counts from the end when it is
    negative; -1 when there is none. The caller holds the lock."""
    if is_tagged_int(index) == 0:
        return -1
    first: int = _first(load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET))
    size: int = load_i64(core, PYLISTOBJECT_LENGTH_OFFSET) - first
    wanted: int = untag_int(index)
    if wanted < 0:
        wanted = wanted + size
    if wanted < 0 or wanted >= size:
        return -1
    return first + wanted


def _no_place(index) -> None:
    if is_tagged_int(index) != 0:
        _raise(_INDEX_ERROR, cstr("deque index out of range"))
    else:
        _raise(_INDEX_ERROR, cstr("cannot fit 'int' into an index-sized integer"))


@c_abi_export("py_deque_item")
def py_deque_item(core, index, changes: int):
    """NEW reference to item ``index`` of a deque that has seen ``changes``
    changes, or any number of them for -1."""
    kept = stack_alloc(8)
    plan = stack_alloc(56)
    store_ptr(kept, 0, null())
    pcc_list_lock(core)
    items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
    if changes >= 0 and changes != untag_int(load_ptr(items, 8)):
        pcc_list_unlock(core)
        _raise(_RUNTIME_ERROR, cstr("deque mutated during iteration"))
        return null()
    place: int = _place(core, index)
    if place < 0:
        pcc_list_unlock(core)
        _no_place(index)
        return null()
    if pcc_gc_try_init_ptr_locked(kept, ptr_add(items, place * 8)) != 0:
        pcc_list_unlock(core)
        return load_ptr(kept, 0)
    store_ptr(kept, 0, pcc_gc_retain_plan_prepare_locked(plan, load_ptr(items, place * 8)))
    pcc_list_unlock(core)
    pcc_gc_retain_plan_finish(plan)
    return load_ptr(kept, 0)


@c_abi_export("py_deque_set")
def py_deque_set(core, index, value) -> None:
    py_incref(value)
    pcc_list_lock(core)
    items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
    place: int = _place(core, index)
    leaving = value
    if place >= 0:
        leaving = load_ptr(items, place * 8)
        store_ptr(items, place * 8, value)
    pcc_list_unlock(core)
    py_decref(leaving)
    if place < 0:
        _no_place(index)


@c_abi_export("py_deque_delete")
def py_deque_delete(core, index) -> None:
    py_deque_delete_checked(core, index, -1)


@c_abi_export("py_deque_delete_checked")
def py_deque_delete_checked(core, index, changes: int) -> None:
    pcc_list_lock(core)
    items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
    if changes >= 0 and changes != untag_int(load_ptr(items, 8)):
        pcc_list_unlock(core)
        _raise(_INDEX_ERROR, cstr("deque mutated during iteration"))
        return
    place: int = _place(core, index)
    if place < 0:
        pcc_list_unlock(core)
        _no_place(index)
        return
    first: int = _first(items)
    end: int = load_i64(core, PYLISTOBJECT_LENGTH_OFFSET)
    leaving = load_ptr(items, place * 8)
    if place - first < end - place:
        memmove(ptr_add(items, (first + 1) * 8), ptr_add(items, first * 8), (place - first) * 8)
        store_ptr(items, first * 8, tag_int(0))
        store_ptr(items, 0, tag_int(first + 1))
    else:
        memmove(ptr_add(items, place * 8), ptr_add(items, (place + 1) * 8), (end - place - 1) * 8)
        store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, end - 1)
    _count_change(items)
    pcc_list_unlock(core)
    py_decref(leaving)


@c_abi_export("py_deque_insert")
def py_deque_insert(core, index: int, value, limit: int) -> None:
    """Put ``value`` before item ``index``, as list.insert counts it."""
    py_incref(value)
    front: int = 1 if index == 0 else 0
    if _lock_with_room(core, front, 1) != 0:
        py_decref(value)
        _raise(_MEMORY_ERROR, null())
        return
    items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
    first: int = _first(items)
    end: int = load_i64(core, PYLISTOBJECT_LENGTH_OFFSET)
    size: int = end - first
    if limit >= 0 and size >= limit:
        pcc_list_unlock(core)
        py_decref(value)
        _raise(_INDEX_ERROR, cstr("deque already at its maximum size"))
        return
    if index < 0:
        index = index + size
        if index < 0:
            index = 0
    if index > size:
        index = size
    if front != 0:
        store_ptr(items, (first - 1) * 8, value)
        store_ptr(items, 0, tag_int(first - 1))
    else:
        place: int = first + index
        memmove(ptr_add(items, (place + 1) * 8), ptr_add(items, place * 8), (end - place) * 8)
        store_ptr(items, place * 8, value)
        store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, end + 1)
    _count_change(items)
    pcc_list_unlock(core)


@c_abi_export("py_deque_rotate")
def py_deque_rotate(core, steps: int) -> None:
    """Move the last ``steps`` items to the front, or for a negative number
    the first ones to the end."""
    while True:
        pcc_list_lock(core)
        items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
        first: int = _first(items)
        end: int = load_i64(core, PYLISTOBJECT_LENGTH_OFFSET)
        size: int = end - first
        if size <= 1:
            pcc_list_unlock(core)
            return
        # The shorter way: at most half the items.
        moved: int = steps % size
        if moved < 0:
            moved = moved + size
        front: int = 1
        room: int = first - _ITEMS
        if moved > size // 2:
            moved = size - moved
            front = 0
            room = load_i64(core, PYLISTOBJECT_CAPACITY_OFFSET) - end
        if room >= moved:
            if front != 0:
                memmove(ptr_add(items, (first - moved) * 8), ptr_add(items, (end - moved) * 8), moved * 8)
                store_ptr(items, 0, tag_int(first - moved))
                store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, end - moved)
            else:
                memmove(ptr_add(items, end * 8), ptr_add(items, first * 8), moved * 8)
                _clear_room(items, first, first + moved)
                store_ptr(items, 0, tag_int(first + moved))
                store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, end + moved)
            _count_change(items)
            pcc_list_unlock(core)
            return
        pcc_list_unlock(core)
        if _lock_with_room(core, front, moved) != 0:
            _raise(_MEMORY_ERROR, null())
            return
        pcc_list_unlock(core)


@c_abi_export("py_deque_reverse")
def py_deque_reverse(core) -> None:
    pcc_list_lock(core)
    items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
    low: int = _first(items)
    high: int = load_i64(core, PYLISTOBJECT_LENGTH_OFFSET) - 1
    while low < high:
        word = load_ptr(items, low * 8)
        store_ptr(items, low * 8, load_ptr(items, high * 8))
        store_ptr(items, high * 8, word)
        low = low + 1
        high = high - 1
    pcc_list_unlock(core)


@c_abi_export("py_deque_items")
def py_deque_items(core):
    """The items as a NEW list."""
    room: int = 4
    while True:
        result = py_list_new(room)
        if ptr_is_null(result) != 0:
            return null()
        pcc_list_lock(core)
        items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
        first: int = _first(items)
        size: int = load_i64(core, PYLISTOBJECT_LENGTH_OFFSET) - first
        if size <= load_i64(result, PYLISTOBJECT_CAPACITY_OFFSET):
            # No other thread has the result yet.
            words = load_ptr(result, PYLISTOBJECT_ITEMS_OFFSET)
            index: int = 0
            while index < size:
                value = load_ptr(items, (first + index) * 8)
                py_incref(value)
                store_ptr(words, index * 8, value)
                index = index + 1
            store_i64(result, PYLISTOBJECT_LENGTH_OFFSET, size)
            pcc_list_unlock(core)
            return result
        pcc_list_unlock(core)
        py_decref(result)
        room = size


def _take_words(taken, words, size: int) -> None:
    """Move the owners of the list ``taken``, which only the caller has, into
    ``words``. It never shares an owner with these: the collector would count
    that one twice."""
    pcc_list_lock(taken)
    memmove(words, load_ptr(taken, PYLISTOBJECT_ITEMS_OFFSET), size * 8)
    store_i64(taken, PYLISTOBJECT_LENGTH_OFFSET, 0)
    pcc_list_unlock(taken)


@c_abi_export("py_deque_extend")
def py_deque_extend(core, taken, front: int) -> None:
    """Move the items of the list ``taken``, which only the caller has, to an
    end of the deque, one after the other."""
    size: int = load_i64(taken, PYLISTOBJECT_LENGTH_OFFSET)
    if size == 0:
        return
    words = malloc(size * 8)
    if ptr_is_null(words) != 0:
        _raise(_MEMORY_ERROR, null())
        return
    _take_words(taken, words, size)
    if _lock_with_room(core, front, size) != 0:
        _release_words(words, 0, size)
        free(words)
        _raise(_MEMORY_ERROR, null())
        return
    items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
    if front != 0:
        first: int = _first(items)
        index: int = 0
        while index < size:
            store_ptr(items, (first - 1 - index) * 8, load_ptr(words, index * 8))
            index = index + 1
        store_ptr(items, 0, tag_int(first - size))
    else:
        end: int = load_i64(core, PYLISTOBJECT_LENGTH_OFFSET)
        memmove(ptr_add(items, end * 8), words, size * 8)
        store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, end + size)
    _count_change(items)
    pcc_list_unlock(core)
    free(words)


@c_abi_export("py_deque_replace")
def py_deque_replace(core, taken, changes: int) -> int:
    """Give the deque the items of the list ``taken``, which only the caller
    has. 0, and nothing is done, when it has not seen ``changes`` changes;
    -1 stands for any number."""
    size: int = load_i64(taken, PYLISTOBJECT_LENGTH_OFFSET)
    room: int = _SMALLEST + size
    fresh = null()
    if room <= _LARGEST:
        fresh = malloc(room * 8)
    if ptr_is_null(fresh) != 0:
        _raise(_MEMORY_ERROR, null())
        return 0
    _take_words(taken, ptr_add(fresh, _ITEMS * 8), size)
    pcc_list_lock(core)
    items = load_ptr(core, PYLISTOBJECT_ITEMS_OFFSET)
    seen: int = untag_int(load_ptr(items, 8))
    if changes >= 0 and changes != seen:
        pcc_list_unlock(core)
        _release_words(fresh, _ITEMS, _ITEMS + size)
        free(fresh)
        return 0
    first: int = _first(items)
    end: int = load_i64(core, PYLISTOBJECT_LENGTH_OFFSET)
    store_ptr(fresh, 0, tag_int(_ITEMS))
    store_ptr(fresh, 8, tag_int(seen + 1))
    store_ptr(core, PYLISTOBJECT_ITEMS_OFFSET, fresh)
    store_i64(core, PYLISTOBJECT_CAPACITY_OFFSET, room)
    store_i64(core, PYLISTOBJECT_LENGTH_OFFSET, _ITEMS + size)
    pcc_list_unlock(core)
    _release_words(items, first, end)
    free(items)
    return 1
