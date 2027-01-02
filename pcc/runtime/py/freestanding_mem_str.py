"""Freestanding pcc-Python memory and string substrate.

This module is compiled into raw C-ABI objects.  It deliberately uses only
``pcc.unsafe`` byte loads/stores and pointer arithmetic: no libc call, managed
Python object, allocator, exception, boxing, or GC service is available here.
The retained musl sources are differential oracles, not this implementation.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_ptr
from pcc.unsafe import (
    function_addr,
    load_i32,
    load_i64,
    load_i8,
    load_ptr,
    logical_shift_left_i64,
    logical_shift_right_i64,
    null,
    ptr_add,
    ptr_diff,
    ptr_is_null,
    store_i32,
    store_i8,
    store_i64,
    wrapping_mul_i64,
)

__pcc_freestanding__ = True


@c_abi_export("memcpy")
def pcc_memcpy(dst, src, size: i64) -> c_ptr:
    # Eight words per iteration, then two.  A byte-at-a-time copy left `memmove` as the
    # #2 leaf (562 of ~10000 samples) when pcc1 compiles a real module; every
    # string, list-grow and object copy in the runtime funnels through here.
    # Two words are loaded before one is stored, from addresses that differ
    # by constants, so that one instruction moves a pair; with more of them
    # at a time a short copy would have registers to save.
    # The tail is one more word ending at `size` (it may overlap the last
    # loop word), and a copy below 16 bytes is a first and a last word (or
    # 4-byte half) read before either is stored: str.join copied its short
    # parts at five instructions a byte.
    if size >= 16:
        last: i64 = load_i64(src, size - 8)
        source = src
        target = dst
        rest: i64 = size - 8
        while rest > 56:
            word0: i64 = load_i64(source, 0)
            word1: i64 = load_i64(source, 8)
            store_i64(target, 0, word0)
            store_i64(target, 8, word1)
            word0 = load_i64(source, 16)
            word1 = load_i64(source, 24)
            store_i64(target, 16, word0)
            store_i64(target, 24, word1)
            word0 = load_i64(source, 32)
            word1 = load_i64(source, 40)
            store_i64(target, 32, word0)
            store_i64(target, 40, word1)
            word0 = load_i64(source, 48)
            word1 = load_i64(source, 56)
            store_i64(target, 48, word0)
            store_i64(target, 56, word1)
            source = ptr_add(source, 64)
            target = ptr_add(target, 64)
            rest = rest - 64
        while rest > 8:
            word0 = load_i64(source, 0)
            word1 = load_i64(source, 8)
            store_i64(target, 0, word0)
            store_i64(target, 8, word1)
            source = ptr_add(source, 16)
            target = ptr_add(target, 16)
            rest = rest - 16
        if rest > 0:
            store_i64(target, 0, load_i64(source, 0))
        # The last word begins `rest` bytes from the target, a few before it
        # when the last pair reached into that word.
        store_i64(ptr_add(target, rest), 0, last)
        return dst
    if size >= 8:
        head: i64 = load_i64(src, 0)
        tail: i64 = load_i64(src, size - 8)
        store_i64(dst, 0, head)
        store_i64(dst, size - 8, tail)
        return dst
    if size >= 4:
        head_half: i64 = load_i32(src, 0)
        tail_half: i64 = load_i32(src, size - 4)
        store_i32(dst, 0, head_half)
        store_i32(dst, size - 4, tail_half)
        return dst
    byte_index: i64 = 0
    while byte_index < size:
        store_i8(dst, byte_index, load_i8(src, byte_index))
        byte_index = byte_index + 1
    return dst


@c_abi_typed_export("mempcpy", "ptr", ("ptr", "ptr", "i64"))
def pcc_mempcpy(dst, src, size: i64) -> c_ptr:
    pcc_memcpy(dst, src, size)
    return ptr_add(dst, size)


@c_abi_export("memmove")
def pcc_memmove(dst, src, size: i64) -> c_ptr:
    # Below 16 bytes every word is read before any is stored, so overlap in
    # either direction is safe. Longer copies run forward (dst below src, or
    # disjoint) or backward, eight words at a time and then two, as memcpy; the
    # word the loops do not reach is read before they store anything and stored last.
    if size < 16:
        if size >= 8:
            head: i64 = load_i64(src, 0)
            tail: i64 = load_i64(src, size - 8)
            store_i64(dst, 0, head)
            store_i64(dst, size - 8, tail)
            return dst
        if size >= 4:
            head_half: i64 = load_i32(src, 0)
            tail_half: i64 = load_i32(src, size - 4)
            store_i32(dst, 0, head_half)
            store_i32(dst, size - 4, tail_half)
            return dst
        small_delta: i64 = ptr_diff(dst, src)
        if small_delta <= 0 or small_delta >= size:
            up: i64 = 0
            while up < size:
                store_i8(dst, up, load_i8(src, up))
                up = up + 1
            return dst
        down: i64 = size
        while down > 0:
            down = down - 1
            store_i8(dst, down, load_i8(src, down))
        return dst
    delta: i64 = ptr_diff(dst, src)
    if delta <= 0 or delta >= size:
        last: i64 = load_i64(src, size - 8)
        source = src
        target = dst
        rest: i64 = size - 8
        while rest > 56:
            word0: i64 = load_i64(source, 0)
            word1: i64 = load_i64(source, 8)
            store_i64(target, 0, word0)
            store_i64(target, 8, word1)
            word0 = load_i64(source, 16)
            word1 = load_i64(source, 24)
            store_i64(target, 16, word0)
            store_i64(target, 24, word1)
            word0 = load_i64(source, 32)
            word1 = load_i64(source, 40)
            store_i64(target, 32, word0)
            store_i64(target, 40, word1)
            word0 = load_i64(source, 48)
            word1 = load_i64(source, 56)
            store_i64(target, 48, word0)
            store_i64(target, 56, word1)
            source = ptr_add(source, 64)
            target = ptr_add(target, 64)
            rest = rest - 64
        while rest > 8:
            word0 = load_i64(source, 0)
            word1 = load_i64(source, 8)
            store_i64(target, 0, word0)
            store_i64(target, 8, word1)
            source = ptr_add(source, 16)
            target = ptr_add(target, 16)
            rest = rest - 16
        if rest > 0:
            store_i64(target, 0, load_i64(source, 0))
        # The last word begins `rest` bytes from the target, a few before it
        # when the last pair reached into that word.
        store_i64(ptr_add(target, rest), 0, last)
        return dst
    # Overlapping and dst > src: copy downward.
    first: i64 = load_i64(src, 0)
    source = ptr_add(src, size)
    target = ptr_add(dst, size)
    rest = size - 8
    while rest > 56:
        source = ptr_add(source, -64)
        target = ptr_add(target, -64)
        word0 = load_i64(source, 48)
        word1 = load_i64(source, 56)
        store_i64(target, 48, word0)
        store_i64(target, 56, word1)
        word0 = load_i64(source, 32)
        word1 = load_i64(source, 40)
        store_i64(target, 32, word0)
        store_i64(target, 40, word1)
        word0 = load_i64(source, 16)
        word1 = load_i64(source, 24)
        store_i64(target, 16, word0)
        store_i64(target, 24, word1)
        word0 = load_i64(source, 0)
        word1 = load_i64(source, 8)
        store_i64(target, 0, word0)
        store_i64(target, 8, word1)
        rest = rest - 64
    while rest > 8:
        source = ptr_add(source, -16)
        target = ptr_add(target, -16)
        word0 = load_i64(source, 0)
        word1 = load_i64(source, 8)
        store_i64(target, 0, word0)
        store_i64(target, 8, word1)
        rest = rest - 16
    if rest > 0:
        store_i64(target, -8, load_i64(source, -8))
    store_i64(dst, 0, first)
    return dst


@c_abi_export("memset")
def pcc_memset(dst, value: i64, size: i64) -> c_ptr:
    # Fill eight bytes per store.  A byte-at-a-time fill is what a naive
    # port looks like and it is what the whole runtime pays for: `memset` plus
    # the allocator's zeroing loop were ~23% of all samples in a
    # `pcc1 -> pcc2` emit worker.  As in memcpy, the word stores need not be
    # aligned (AArch64 and x86-64 user memory take unaligned words), so
    # nothing is stored a byte at a time from 4 bytes up: 16 bytes or more
    # are word pairs from the start and one pair ending at the size (it may
    # overlap the last loop pair), 8 to 15 a first and a last word, 4 to 7 a
    # first and a last half.  Every object allocation zeroes its cell here;
    # the aligned head and byte tail this replaces cost 56 instructions for
    # the handler's typical 48 to 80 bytes.  Constants stay inline:
    # module-level ints are zeroed in stripped freestanding objects, and
    # helper functions are not permitted here (every function must be a
    # c_abi_export).  A zero fill needs no byte pattern.
    byte: i64 = value & 255
    word: i64 = 0
    if byte != 0:
        word = wrapping_mul_i64(byte, 72340172838076673)
    if size >= 16:
        cursor = dst
        last_pair = ptr_add(dst, size - 16)
        rest: i64 = size - 16
        while rest >= 48:
            store_i64(cursor, 0, word)
            store_i64(cursor, 8, word)
            store_i64(cursor, 16, word)
            store_i64(cursor, 24, word)
            store_i64(cursor, 32, word)
            store_i64(cursor, 40, word)
            store_i64(cursor, 48, word)
            store_i64(cursor, 56, word)
            cursor = ptr_add(cursor, 64)
            rest = rest - 64
        while rest > 0:
            store_i64(cursor, 0, word)
            store_i64(cursor, 8, word)
            cursor = ptr_add(cursor, 16)
            rest = rest - 16
        store_i64(last_pair, 0, word)
        store_i64(last_pair, 8, word)
        return dst
    if size >= 8:
        store_i64(dst, 0, word)
        store_i64(dst, size - 8, word)
        return dst
    if size >= 4:
        store_i32(dst, 0, word)
        store_i32(dst, size - 4, word)
        return dst
    index: i64 = 0
    while index < size:
        store_i8(dst, index, byte)
        index = index + 1
    return dst


@c_abi_typed_export("pcc_buffer_capacity", "i64", ("i64", "i64", "i64", "i64"))
def buffer_capacity(current: i64, required: i64, extra: i64, ceiling: i64) -> i64:
    """Geometric growth in caller units. Never wrap or round above the limit."""
    if current < 0 or required < 0 or extra < 0 or current > ceiling or required > ceiling:
        return -1
    if required <= current:
        return current
    if extra > ceiling or current > (ceiling - extra) // 2:
        return required
    grown: i64 = current * 2 + extra
    return required if required > grown else grown


@c_abi_typed_export("pcc_buffer_concat", "i64", ("ptr", "i64", "ptr", "i64", "ptr", "i64"))
def buffer_concat(dst: c_ptr, room: i64, left: c_ptr, n: i64, right: c_ptr, m: i64) -> i64:
    """Join into fresh storage. Check both lengths before either write."""
    if n < 0 or m < 0 or n > room or m > room - n:
        return -1
    if n > 0:
        pcc_memcpy(dst, left, n)
    if m > 0:
        pcc_memcpy(ptr_add(dst, n), right, m)
    return n + m


@c_abi_typed_export("pcc_buffer_join", "i64", ("ptr", "i64", "ptr", "i64", "ptr", "i64"))
def buffer_join(dst: c_ptr, room: i64, parts: c_ptr, count: i64, sep: c_ptr, width: i64) -> i64:
    """Borrow count consecutive (pointer, byte length) pairs until return."""
    if room < 0 or count < 0 or width < 0 or count > 576460752303423487:
        return -1
    used: i64 = 0
    index: i64 = 0
    while index < count:
        if index > 0:
            if width > room - used:
                return -1
            if width > 0 and not ptr_is_null(dst):
                pcc_memcpy(ptr_add(dst, used), sep, width)
            used += width
        size: i64 = load_i64(parts, index * 16 + 8)
        if size < 0 or size > room - used:
            return -1
        if size > 0 and not ptr_is_null(dst):
            pcc_memcpy(ptr_add(dst, used), load_ptr(parts, index * 16), size)
        used += size
        index += 1
    return used


@c_abi_typed_export("pcc_buffer_repeat", "i64", ("ptr", "i64", "ptr", "i64", "i64"))
def buffer_repeat(dst: c_ptr, room: i64, src: c_ptr, n: i64, count: i64) -> i64:
    """Repeat into fresh storage, doubling the initialized prefix at each step."""
    if room < 0 or n < 0 or count < 0:
        return -1
    if n == 0 or count == 0:
        return 0
    if count > room // n:
        return -1
    total: i64 = n * count
    if ptr_is_null(dst):
        return total
    pcc_memcpy(dst, src, n)
    used: i64 = n
    while used < total:
        chunk: i64 = total - used
        if chunk > used:
            chunk = used
        pcc_memcpy(ptr_add(dst, used), dst, chunk)
        used += chunk
    return total


@c_abi_typed_export("pcc_buffer_move", "i64", ("ptr", "i64", "ptr", "i64"))
def buffer_move(dst: c_ptr, room: i64, src: c_ptr, available: i64) -> i64:
    """Copy the shorter initialized window, including overlapping windows."""
    count: i64 = room if room < available else available
    if count <= 0:
        return 0
    pcc_memmove(dst, src, count)
    return count


@c_abi_typed_export("pcc_buffer_fill", "void", ("ptr", "i64", "i64"))
def buffer_fill(dst: c_ptr, size: i64, byte: i64) -> None:
    if size > 0:
        pcc_memset(dst, byte, size)


@c_abi_typed_export("pcc_buffer_reverse", "void", ("ptr", "i64", "i64"))
def buffer_reverse(data: c_ptr, count: i64, width: i64) -> None:
    """Reverse fixed-width elements in place, preserving each bit pattern."""
    if width <= 0 or count < 2:
        return
    left: i64 = 0
    right: i64 = (count - 1) * width
    while left < right:
        column: i64 = 0
        while column < width:
            saved: i64 = load_i8(data, left + column)
            store_i8(data, left + column, load_i8(data, right + column))
            store_i8(data, right + column, saved)
            column += 1
        left += width
        right -= width


@c_abi_typed_export("pcc_buffer_byteswap", "void", ("ptr", "i64", "i64"))
def buffer_byteswap(data: c_ptr, count: i64, width: i64) -> None:
    """Reverse bytes inside each component without changing component order."""
    if width > 1:
        i: i64 = 0
        while i < count:
            buffer_reverse(ptr_add(data, i * width), width, 1)
            i += 1


@c_abi_typed_export("pcc_buffer_copy_strided", "void", ("ptr", "i64", "ptr", "i64", "i64", "i64"))
def buffer_copy_strided(dst: c_ptr, to_step: i64, src: c_ptr, from_step: i64, count: i64, width: i64) -> None:
    """Gather or scatter disjoint buffers. Strides are signed byte distances.

    An assignment with arbitrary aliases needs a snapshot before scattering.
    The caller owns that storage and all bounds, including the first element
    of a reversed view.
    """
    index: i64 = 0
    while index < count:
        if width == 1:
            store_i8(dst, index * to_step, load_i8(src, index * from_step))
        else:
            pcc_memcpy(ptr_add(dst, index * to_step), ptr_add(src, index * from_step), width)
        index += 1


@c_abi_export("bzero")
def pcc_bzero(dst, size: i64) -> None:
    pcc_memset(dst, 0, size)


@c_abi_export("explicit_bzero")
def pcc_explicit_bzero(dst, size: i64) -> None:
    # The freestanding compilation contract does not run an optimizer that
    # may erase this loop. Keep it separate from memset so the secure-clear
    # symbol remains an explicit byte-store body in both backends.
    i: i64 = 0
    while i < size:
        store_i8(dst, i, 0)
        i = i + 1


@c_abi_export("memcmp")
def pcc_memcmp(lhs, rhs, size: i64) -> i64:
    # Four words at a time, then one, and a last one ending at the size. The
    # byte loop finds the first difference inside the first unequal word, or
    # compares fewer than eight bytes.
    i: i64 = 0
    if size >= 8:
        last: i64 = size - 8
        blocks: i64 = size - 32
        same: i64 = 1
        while same != 0 and i <= blocks:
            if ((load_i64(lhs, i) ^ load_i64(rhs, i))
                    | (load_i64(lhs, i + 8) ^ load_i64(rhs, i + 8))
                    | (load_i64(lhs, i + 16) ^ load_i64(rhs, i + 16))
                    | (load_i64(lhs, i + 24) ^ load_i64(rhs, i + 24))) != 0:
                same = 0
            else:
                i = i + 32
        same = 1
        while same != 0 and i < last:
            if load_i64(lhs, i) != load_i64(rhs, i):
                same = 0
            else:
                i = i + 8
        if same != 0:
            if load_i64(lhs, last) == load_i64(rhs, last):
                return 0
            i = last
    elif size >= 4:
        # Four bytes from each end are all of them.
        if (load_i32(lhs, 0) == load_i32(rhs, 0)
                and load_i32(lhs, size - 4) == load_i32(rhs, size - 4)):
            return 0
    while i < size:
        a: i64 = load_i8(lhs, i) & 255
        b: i64 = load_i8(rhs, i) & 255
        if a != b:
            return a - b
        i = i + 1
    return 0


@c_abi_export("memchr")
def pcc_memchr(ptr, value: i64, size: i64) -> c_ptr:
    # Two words per test, then the last one or two. ``differ`` is all ones in
    # a byte that is the target, and ``marks`` has the top bit of such a byte.
    # Another byte may be marked too, but only above one that is the target,
    # so the lowest mark is the first match: pcc/proof/first_byte.py.
    target: i64 = value & 255
    if size < 8:
        at: i64 = 0
        while at < size:
            if (load_i8(ptr, at) & 255) == target:
                return ptr_add(ptr, at)
            at = at + 1
        return null()
    others: i64 = wrapping_mul_i64(target, 72340172838076673) ^ -1
    word = ptr
    last = ptr_add(ptr, size - 8)
    marks: i64 = 0
    marks_next: i64 = 0
    while ptr_diff(last, word) > 8:
        differ: i64 = load_i64(word, 0) ^ others
        differ_next: i64 = load_i64(word, 8) ^ others
        marks = (-72340172838076674 - differ) & differ
        marks_next = (-72340172838076674 - differ_next) & differ_next
        if ((marks | marks_next) & -9187201950435737472) != 0:
            break
        word = ptr_add(word, 16)
    marks = marks & -9187201950435737472
    if marks == 0:
        marks = marks_next & -9187201950435737472
        if marks != 0:
            word = ptr_add(word, 8)
        else:
            if ptr_diff(last, word) > 0:
                differ = load_i64(word, 0) ^ others
                marks = (-72340172838076674 - differ) & differ & -9187201950435737472
            if marks == 0:
                word = last
                differ = load_i64(word, 0) ^ others
                marks = (-72340172838076674 - differ) & differ & -9187201950435737472
                if marks == 0:
                    return null()
    # The bytes below the lowest mark, counted by the top byte of a product.
    lowest: i64 = logical_shift_right_i64(marks, 7)
    below: i64 = (lowest - 1) & (lowest ^ -1) & 72340172838076673
    return ptr_add(word, logical_shift_right_i64(wrapping_mul_i64(below, 72340172838076673), 56))


@c_abi_export("pcc_byte_difference_mask")
def _bytes_that_differ(word: i64, repeated: i64) -> i64:
    """The top bit of each byte in which ``word`` is not like ``repeated``.

    A byte of the difference is zero exactly where its low seven bits plus
    127 leave its top bit clear and that bit was clear before; no sum
    carries into the next byte.
    """
    differ: i64 = word ^ repeated
    return (((differ & 9187201950435737471) + 9187201950435737471) | differ) & -9187201950435737472


@c_abi_typed_export("pcc_byte_last_index", "i64", ("ptr", "i64", "i64"))
def _byte_before(data: c_ptr, count: i64, byte: i64) -> i64:
    """The place of the last ``byte`` in the first ``count`` bytes, or -1."""
    byte = byte & 255
    repeated: i64 = wrapping_mul_i64(byte, 72340172838076673)
    at: i64 = i64(count)
    while at >= 8:
        apart: i64 = _bytes_that_differ(i64(load_i64(data, at - 8)), repeated)
        if apart != -9187201950435737472:
            break
        at = at - 8
    while at > 0:
        at = at - 1
        if (load_i8(data, at) & 0xFF) == byte:
            return at
    return -1


@c_abi_typed_export("pcc_byte_count", "i64", ("ptr", "i64", "i64"))
def pcc_byte_count(data: c_ptr, count: i64, byte: i64) -> i64:
    """How often ``byte`` is among the first ``count`` bytes at ``data``."""
    repeated: i64 = i64(wrapping_mul_i64(byte, 72340172838076673))
    end: i64 = i64(count)
    total: i64 = 0
    at: i64 = 0
    while at + 8 <= end:
        # Each byte of ``sums`` counts the hits of one column of at most 255
        # words, so no column carries into the next one.
        sums: i64 = 0
        stop: i64 = at + 2040
        if stop > end - 7:
            stop = end - 7
        while at < stop:
            differ: i64 = _bytes_that_differ(i64(load_i64(data, at)), repeated)
            sums = sums + (((differ >> 7) & 72340172838076673) ^ 72340172838076673)
            at = at + 8
        pairs: i64 = (sums & 71777214294589695) + ((sums >> 8) & 71777214294589695)
        lanes: i64 = i64(wrapping_mul_i64(pairs, 281479271743489))
        total = total + ((lanes >> 48) & 65535)
    while at < end:
        if (load_i8(data, at) & 0xFF) == byte:
            total = total + 1
        at = at + 1
    return total


@c_abi_export("memrchr")
def pcc_memrchr(ptr, value: i64, size: i64) -> c_ptr:
    at: i64 = _byte_before(ptr, size, value)
    return null() if at < 0 else ptr_add(ptr, at)


@c_abi_typed_export("pcc_byte_index", "i64", ("ptr", "i64", "i64"))
def byte_index(data: c_ptr, size: i64, byte: i64) -> i64:
    found = pcc_memchr(data, byte, size)
    if ptr_is_null(found):
        return -1
    return ptr_diff(found, data)


@c_abi_typed_export("memccpy", "ptr", ("ptr", "ptr", "i32", "i64"))
def pcc_memccpy(dst: c_ptr, src: c_ptr, value: i64, size: i64) -> c_ptr:
    """Copy through the first matching byte and return the next destination."""
    end: i64 = byte_index(src, size, value)
    if end < 0:
        pcc_memcpy(dst, src, size)
        return null()
    return pcc_mempcpy(dst, src, end + 1)


@c_abi_typed_export("pcc_byte_compare", "i64", ("ptr", "i64", "ptr", "i64"))
def byte_compare(left: c_ptr, n: i64, right: c_ptr, m: i64) -> i64:
    """A three-way order over unsigned bytes, including embedded zeroes."""
    common: i64 = n if n < m else m
    order: i64 = pcc_memcmp(left, right, common)
    if order != 0:
        return -1 if order < 0 else 1
    if n == m:
        return 0
    return -1 if n < m else 1


@c_abi_typed_export("pcc_byte_prefix", "i64", ("ptr", "i64", "ptr", "i64"))
def byte_prefix(data: c_ptr, n: i64, part: c_ptr, m: i64) -> i64:
    if m > n:
        return 0
    return 1 if pcc_memcmp(data, part, m) == 0 else 0


@c_abi_typed_export("pcc_byte_suffix", "i64", ("ptr", "i64", "ptr", "i64"))
def byte_suffix(data: c_ptr, n: i64, part: c_ptr, m: i64) -> i64:
    if m > n:
        return 0
    if m == 0:
        return 1
    return 1 if pcc_memcmp(ptr_add(data, n - m), part, m) == 0 else 0


@c_abi_typed_export("pcc_byte_find_from", "i64", ("ptr", "i64", "ptr", "i64", "i64", "i64"))
def _find(hay: c_ptr, size: i64, part: c_ptr, width: i64, start: i64, step: i64) -> i64:
    """Lengths and offsets in bytes. A UTF-16 candidate must start on a unit boundary."""
    if start < 0 or start > size or width < 0 or (step != 1 and step != 2):
        return -1
    if width == 0:
        return start
    last: i64 = size - width
    if start > last:
        return -1
    first: i64 = load_i8(part, 0) & 255
    at: i64 = start
    while at <= last:
        found = pcc_memchr(ptr_add(hay, at), first, last - at + 1)
        if ptr_is_null(found):
            return -1
        at = ptr_diff(found, hay)
        if step == 2 and at & 1:
            at = at + 1
            continue
        if width == 1 or pcc_memcmp(ptr_add(found, 1), ptr_add(part, 1), width - 1) == 0:
            return at
        at = at + step
    return -1


@c_abi_typed_export("pcc_byte_rfind_from", "i64", ("ptr", "ptr", "i64", "i64", "i64"))
def _rfind(hay: c_ptr, part: c_ptr, width: i64, last: i64, step: i64) -> i64:
    if last < 0:
        return -1
    if width == 0:
        return last
    first: i64 = load_i8(part, 0) & 255
    before: i64 = last + 1
    while before > 0:
        before = _byte_before(hay, before, first)
        if before < 0:
            return -1
        if step == 2 and before & 1:
            continue
        if width == 1 or pcc_memcmp(ptr_add(hay, before + 1), ptr_add(part, 1), width - 1) == 0:
            return before
        before = before - (step - 1)
    return -1


@c_abi_typed_export("pcc_byte_find", "i64", ("ptr", "i64", "ptr", "i64"))
def pcc_byte_find(hay: c_ptr, n: i64, part: c_ptr, m: i64) -> i64:
    return _find(hay, n, part, m, 0, 1)


@c_abi_typed_export("pcc_byte_rfind", "i64", ("ptr", "i64", "ptr", "i64"))
def pcc_byte_rfind(hay: c_ptr, n: i64, part: c_ptr, m: i64) -> i64:
    return _rfind(hay, part, m, n - m, 1)


@c_abi_typed_export("pcc_byte_occurrences", "i64", ("ptr", "i64", "ptr", "i64"))
def pcc_byte_occurrences(hay: c_ptr, n: i64, part: c_ptr, m: i64) -> i64:
    """Count nonoverlapping matches. Empty byte patterns include both endpoints."""
    if m == 0:
        return n + 1
    if m == 1:
        return pcc_byte_count(hay, n, load_i8(part, 0) & 255)
    total: i64 = 0
    at: i64 = 0
    while at <= n - m:
        at = _find(hay, n, part, m, at, 1)
        if at < 0:
            break
        total += 1
        at += m
    return total


@c_abi_typed_export("pcc_buffer_replace", "i64",
                    ("ptr", "i64", "ptr", "i64", "ptr", "i64", "ptr", "i64", "i64", "i64"))
def buffer_replace(dst: c_ptr, room: i64, data: c_ptr, n: i64, old: c_ptr, m: i64,
                   new: c_ptr, k: i64, limit: i64, unit: i64) -> i64:
    """Measure with a null destination, or write a fresh, disjoint buffer.

    Lengths are bytes. Empty patterns match at each byte or UTF-16 gap.
    Recheck space on the write pass even if the caller measured the input.
    A negative result discards the unpublished destination.
    """
    if n < 0 or m < 0 or k < 0 or room < 0 or limit < 0 or (unit != 1 and unit != 2):
        return -1
    if unit == 2 and (n | m | k) & 1:
        return -1
    measure: i64 = ptr_is_null(dst)
    source: i64 = 0
    written: i64 = 0
    hits: i64 = 0
    while hits < limit:
        at: i64 = source
        if m > 0:
            at = _find(data, n, old, m, source, unit)
            if at < 0:
                break
        elif hits > 0:
            if source == n:
                break
            at += unit
        kept: i64 = at - source
        if kept > room - written or k > room - written - kept:
            return -1
        if measure == 0:
            if kept > 0:
                pcc_memcpy(ptr_add(dst, written), ptr_add(data, source), kept)
            if k > 0:
                pcc_memcpy(ptr_add(dst, written + kept), new, k)
        written += kept + k
        source = at + m
        hits += 1
    rest: i64 = n - source
    if rest > room - written:
        return -1
    if measure == 0 and rest > 0:
        pcc_memcpy(ptr_add(dst, written), ptr_add(data, source), rest)
    return written + rest


@c_abi_typed_export("pcc_units_find", "i64", ("ptr", "i64", "ptr", "i64", "i64"))
def units_find(hay: c_ptr, n: i64, part: c_ptr, m: i64, start: i64) -> i64:
    """Unit counts, for either byte order when both inputs have the same one."""
    if start < 0:
        start = 0
    if start > n:
        start = n
    at: i64 = _find(hay, n * 2, part, m * 2, start * 2, 2)
    return -1 if at < 0 else at >> 1


@c_abi_typed_export("pcc_units_rfind", "i64", ("ptr", "i64", "ptr", "i64", "i64"))
def units_rfind(hay: c_ptr, n: i64, part: c_ptr, m: i64, start: i64) -> i64:
    if start < 0 or m > n:
        return -1
    last: i64 = n - m
    if start < last:
        last = start
    at: i64 = _rfind(hay, part, m * 2, last * 2, 2)
    return -1 if at < 0 else at >> 1


@c_abi_export("strlen")
def pcc_strlen(ptr) -> i64:
    # A byte loop: the C strings measured here (module and attribute names)
    # are short, and an aligned word scan with its byte head measured 25%
    # more instructions per call on the handler (arm h23-swar).
    size: i64 = 0
    while load_i8(ptr, size) != 0:
        size = size + 1
    return size


@c_abi_export("strstr")
def strstr(text, wanted) -> c_ptr:
    width: i64 = pcc_strlen(wanted)
    if width == 0:
        return text
    at: i64 = pcc_byte_find(text, pcc_strlen(text), wanted, width)
    return null() if at < 0 else ptr_add(text, at)


@c_abi_export("strnlen")
def pcc_strnlen(ptr, limit: i64) -> i64:
    size: i64 = 0
    while size < limit and load_i8(ptr, size) != 0:
        size = size + 1
    return size


@c_abi_export("strcpy")
def pcc_strcpy(dst, src) -> c_ptr:
    index: i64 = 0
    while True:
        byte: i64 = load_i8(src, index) & 255
        store_i8(dst, index, byte)
        if byte == 0:
            return dst
        index = index + 1


@c_abi_typed_export("strncpy", "ptr", ("ptr", "ptr", "i64"))
def pcc_strncpy(dst, src, size: i64) -> c_ptr:
    # Copy at most size source bytes. Once NUL is reached, pad the remaining
    # destination without reading past the source. A full copy adds no NUL.
    index: i64 = 0
    while index < size:
        byte: i64 = load_i8(src, index) & 255
        if byte == 0:
            break
        store_i8(dst, index, byte)
        index = index + 1
    while index < size:
        store_i8(dst, index, 0)
        index = index + 1
    return dst


@c_abi_export("strcat")
def pcc_strcat(dst, src) -> c_ptr:
    length = pcc_strlen(dst)
    pcc_strcpy(ptr_add(dst, length), src)
    return dst


@c_abi_export("strchrnul")
def pcc_strchrnul(ptr, value: i64) -> c_ptr:
    target: i64 = value & 255
    i: i64 = 0
    while True:
        byte: i64 = load_i8(ptr, i) & 255
        if byte == target or byte == 0:
            return ptr_add(ptr, i)
        i = i + 1


@c_abi_export("strchr")
def pcc_strchr(ptr, value: i64) -> c_ptr:
    found = pcc_strchrnul(ptr, value)
    target: i64 = value & 255
    if (load_i8(found, 0) & 255) == target:
        return found
    return null()


@c_abi_export("strrchr")
def pcc_strrchr(ptr, value: i64) -> c_ptr:
    target: i64 = value & 255
    last = null()
    i: i64 = 0
    while True:
        byte: i64 = load_i8(ptr, i) & 255
        if byte == target:
            last = ptr_add(ptr, i)
        if byte == 0:
            return last
        i = i + 1


@c_abi_export("pcc_memmove_address")
def pcc_memmove_address() -> c_ptr:
    return function_addr("memmove")


@c_abi_export("pcc_memset_address")
def pcc_memset_address() -> c_ptr:
    return function_addr("memset")


@c_abi_export("strcmp")
def pcc_strcmp(lhs, rhs) -> i64:
    i: i64 = 0
    while True:
        a: i64 = load_i8(lhs, i) & 255
        b: i64 = load_i8(rhs, i) & 255
        if a != b:
            return a - b
        if a == 0:
            return 0
        i = i + 1


@c_abi_export("strncmp")
def pcc_strncmp(lhs, rhs, size: i64) -> i64:
    i: i64 = 0
    while i < size:
        a: i64 = load_i8(lhs, i) & 255
        b: i64 = load_i8(rhs, i) & 255
        if a != b:
            return a - b
        if a == 0:
            return 0
        i = i + 1
    return 0


@c_abi_export("pcc_name_bytes_hash")
def pcc_name_bytes_hash(text, length: i64) -> i64:
    # The name-key cache's hash (py_module_attrs_runtime._name_entry) of the
    # length bytes at text, which the caller measured with strlen, so every
    # load stays inside the name: 8 bytes or more are read in 8-byte words,
    # the last one ending at the final byte (it overlaps its predecessor
    # unless the length is a multiple of 8); fewer as two overlapping 4-byte
    # words or byte by byte. A product's bit k depends only on input bits up
    # to k, so each round folds the high half back down, and the two closing
    # rounds carry the last word's high bytes into the low bits a slot index
    # uses. Constants stay inline: module-level ints are zeroed in stripped
    # freestanding objects.
    h: i64 = length + 1
    if length >= 8:
        offset: i64 = 0
        while offset + 8 < length:
            h = wrapping_mul_i64(h ^ load_i64(text, offset), -7046029254386353131)
            h = h ^ logical_shift_right_i64(h, 32)
            offset = offset + 8
        h = h ^ load_i64(text, length - 8)
    elif length >= 4:
        low: i64 = load_i32(text, 0) & 4294967295
        high: i64 = load_i32(text, length - 4) & 4294967295
        h = h ^ low ^ logical_shift_left_i64(high, 32)
    else:
        index: i64 = 0
        while index < length:
            h = h ^ logical_shift_left_i64(load_i8(text, index) & 255, index * 8)
            index = index + 1
    h = wrapping_mul_i64(h, -7046029254386353131)
    h = h ^ logical_shift_right_i64(h, 32)
    h = wrapping_mul_i64(h, -7046029254386353131)
    return h ^ logical_shift_right_i64(h, 32)
