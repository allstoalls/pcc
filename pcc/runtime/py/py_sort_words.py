"""Sort machine words, alone or each with the index that belongs to it.

sorted() and list.sort() order the keys that a word can stand for by their
words: small ints and floats by all of it, strs and tuples by where it
differs (py_obj_ops_compare makes the words). A radix sort needs no
comparison, so it mispredicts none.

The functions read and write only the arrays that they are given. They
allocate nothing, hold no object and take no lock, so the caller may hold
the lock of the list that the words are from.
"""

from pcc.extern import c_abi_export
from pcc.unsafe import load_i64, load_ptr, logical_shift_right_i64, memmove, memset, null, ptr_add, ptr_eq, ptr_is_null, ptr_to_int, stack_alloc, store_i64

__pcc_runtime_port__ = True

# So few words are inserted into their places one by one.
_FEW = 24
_BUCKET_BYTES = 256 * 8


def _insert_each(words, order, count: int) -> None:
    index: int = 1
    while index < count:
        word: int = load_i64(words, index * 8)
        place: int = index
        while place > 0 and load_i64(words, place * 8 - 8) > word:
            store_i64(words, place * 8, load_i64(words, place * 8 - 8))
            place = place - 1
        if place != index:
            store_i64(words, place * 8, word)
            if ptr_is_null(order) == 0:
                moved: int = load_i64(order, index * 8)
                memmove(ptr_add(order, place * 8 + 8), ptr_add(order, place * 8), (index - place) * 8)
                store_i64(order, place * 8, moved)
        index = index + 1


def _spread(words, order, to_words, to_order, count: int, low: int, shift: int) -> int:
    """One pass: the words go to the other array by eight of their bits, in
    their order where these are equal. 0, with nothing moved, when all are."""
    places = stack_alloc(_BUCKET_BYTES)
    memset(places, 0, _BUCKET_BYTES)
    index: int = 0
    while index < count:
        bucket: int = (logical_shift_right_i64(load_i64(words, index * 8) - low, shift) & 255) * 8
        store_i64(places, bucket, load_i64(places, bucket) + 1)
        index = index + 1
    if load_i64(places, bucket) == count:
        return 0
    total: int = 0
    bucket = 0
    while bucket < _BUCKET_BYTES:
        size: int = load_i64(places, bucket)
        store_i64(places, bucket, total)
        total = total + size
        bucket = bucket + 8
    index = 0
    if ptr_is_null(order) != 0:
        while index < count:
            word: int = load_i64(words, index * 8)
            bucket = (logical_shift_right_i64(word - low, shift) & 255) * 8
            place: int = load_i64(places, bucket)
            store_i64(places, bucket, place + 1)
            store_i64(to_words, place * 8, word)
            index = index + 1
        return 1
    while index < count:
        word = load_i64(words, index * 8)
        bucket = (logical_shift_right_i64(word - low, shift) & 255) * 8
        place = load_i64(places, bucket)
        store_i64(places, bucket, place + 1)
        store_i64(to_words, place * 8, word)
        store_i64(to_order, place * 8, load_i64(order, index * 8))
        index = index + 1
    return 1


def _lowest_bit_read(span: int, count: int) -> int:
    """The passes read the top bits of a word, enough of them to part most
    of ``count`` evenly spread words. ``span`` has no sign."""
    width: int = 0
    while width < 64 and logical_shift_right_i64(span, width) != 0:
        width = width + 1
    read: int = 16
    while read < 56 and (count >> (read - 6)) != 0:
        read = read + 8
    return width - read if width > read else 0


def _turn_round(words, count: int) -> None:
    low: int = 0
    high: int = count - 1
    while low < high:
        held: int = load_i64(words, low * 8)
        store_i64(words, low * 8, load_i64(words, high * 8))
        store_i64(words, high * 8, held)
        low = low + 1
        high = high - 1


def _in_one_run(words, order, count: int) -> int:
    """1 when the words are sorted already, or now because each one was below
    the one before it: no two of these are equal, so turned round they are
    sorted. Else 0, with nothing moved."""
    index: int = 1
    if load_i64(words, 0) <= load_i64(words, 8):
        while index < count and load_i64(words, index * 8 - 8) <= load_i64(words, index * 8):
            index = index + 1
        return 1 if index == count else 0
    while index < count and load_i64(words, index * 8 - 8) > load_i64(words, index * 8):
        index = index + 1
    if index < count:
        return 0
    _turn_round(words, count)
    if ptr_is_null(order) == 0:
        _turn_round(order, count)
    return 1


@c_abi_export("pcc_sort_words")
def pcc_sort_words(words, order, spare_words, spare_order, count: int) -> None:
    """Sort signed words upwards, and with them the words of ``order`` if
    that is not NULL. Equal words keep their order. The spare arrays have
    room for ``count`` words each."""
    if count <= _FEW:
        _insert_each(words, order, count)
        return
    if _in_one_run(words, order, count) != 0:
        return
    low: int = load_i64(words, 0)
    high: int = low
    index: int = 1
    while index < count:
        word: int = load_i64(words, index * 8)
        if word < low:
            low = word
        if word > high:
            high = word
        index = index + 1
    # The distance from the lowest word has 64 bits and no sign.
    span: int = high - low
    if span == 0:
        return
    lowest: int = _lowest_bit_read(span, count)
    from_words = words
    from_order = order
    to_words = spare_words
    to_order = spare_order
    shift: int = lowest
    while shift < 64 and logical_shift_right_i64(span, shift) != 0:
        if _spread(from_words, from_order, to_words, to_order, count, low, shift) != 0:
            held = from_words
            from_words = to_words
            to_words = held
            held = from_order
            from_order = to_order
            to_order = held
        shift = shift + 8
    if ptr_eq(from_words, words) == 0:
        memmove(words, spare_words, count * 8)
        if ptr_is_null(order) == 0:
            memmove(order, spare_order, count * 8)
    if lowest == 0:
        return
    # What the passes left together differs in the bits below at most.
    start: int = 0
    while start < count:
        top: int = logical_shift_right_i64(load_i64(words, start * 8) - low, lowest)
        end: int = start + 1
        while end < count and logical_shift_right_i64(load_i64(words, end * 8) - low, lowest) == top:
            end = end + 1
        if end - start > 1:
            group_order = null()
            if ptr_is_null(order) == 0:
                group_order = ptr_add(order, start * 8)
            pcc_sort_words(ptr_add(words, start * 8), group_order, spare_words, spare_order, end - start)
        start = end


@c_abi_export("pcc_sort_tagged_items")
def pcc_sort_tagged_items(items, spare, count: int, reverse: int) -> int:
    """Sort an array of small ints. 1, or 0 with the array unchanged when
    one of the ``count`` items, which are at least one, is another object.

    A small int is its word, and the word orders as the int does. Equal ones
    are the same object, so there is no order to keep among them.
    """
    index: int = 0
    tags: int = 1
    while index < count:
        tags = tags & ptr_to_int(load_ptr(items, index * 8))
        index = index + 1
    if (tags & 1) == 0:
        return 0
    index = 1
    if load_i64(items, 0) <= load_i64(items, count * 8 - 8):
        while index < count and load_i64(items, index * 8 - 8) <= load_i64(items, index * 8):
            index = index + 1
        if index < count:
            pcc_sort_words(items, null(), spare, null(), count)
        if reverse == 0:
            return 1
    else:
        while index < count and load_i64(items, index * 8 - 8) >= load_i64(items, index * 8):
            index = index + 1
        if index == count and reverse != 0:
            return 1
        if index < count:
            pcc_sort_words(items, null(), spare, null(), count)
            if reverse == 0:
                return 1
    _turn_round(items, count)
    return 1
