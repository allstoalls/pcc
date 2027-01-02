"""The compressing half of the zlib for systems without one, and its function table.

The functions have the C signatures and results of zlib's deflate. A block of
at most 65535 bytes is collected, searched for repeats through hash chains, and
written in the smallest of the three block forms of RFC 1951. The output is a
valid stream of the same container (RFC 1950, RFC 1952), not the same bytes that
zlib writes. ``pcc_zlib_deflate_function`` gives ``zlib.py`` the addresses.
"""
from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int64, c_ptr, extern
from pcc.unsafe import (
    calloc, free, function_addr, global_addr, load_i8, load_i32, load_i64, load_ptr, malloc, memcpy, memmove, memset,
    null, ptr_add, ptr_is_null, store_i8, store_i32, store_i64, store_ptr, target_sys_platform,
)

__pcc_freestanding__ = True

crc32_update = extern("pcc_zlib_crc32_update", (c_int64, c_ptr, c_int64), c_int64)
adler32_update = extern("pcc_zlib_adler32_update", (c_int64, c_ptr, c_int64), c_int64)

# The z_stream that zlib.py lays out, on every system.
NEXT_IN = 0
AVAIL_IN = 8
TOTAL_IN = 16
NEXT_OUT = 24
AVAIL_OUT = 32
TOTAL_OUT = 40
MSG = 48
STATE = 56
ADLER = 96

STATUS = 0  # 0 before the header, 1 in the data, 2 after the last block
WRAP = 8  # 0 raw, 1 zlib, 2 gzip
LEVEL = 16
STRATEGY = 24
WBITS = 32
CHECK = 40
TOTAL = 48
HOLD = 56
BITS = 64
PENDING_SIZE = 72
PENDING_DONE = 80
START = 88  # of the block in the buffer; the bytes before it are history
FILLED = 96
BASE = 104  # the position in the stream of the buffer's first byte
FLOOR = 112  # no repeat starts before this position
FLUSHED = 120  # the flush that nothing has followed
SYMBOL_COUNT = 128
DICTIONARY = 136
LIT_FREQ = 192  # i32[288]
DIST_FREQ = 1344  # i32[32]
CL_FREQ = 1472  # i32[32]
LIT_LEN = 1600  # i32[288]
DIST_LEN = 2752  # i32[32]
CL_LEN = 2880  # i32[32]
LIT_CODE = 3008  # i32[288]
DIST_CODE = 4160  # i32[32]
CL_CODE = 4288  # i32[32]
RUNS = 4416  # i32[320]: extra bits << 8 | symbol
COUNTS = 5696  # i32[32]
SORTED = 5824  # i64[288]: frequency << 16 | symbol
WORK = 8128  # i64[288]
HEAD = 10432  # i64[32768]: a position + 1
PREVIOUS = 272576  # i64[32768]
SYMBOLS = 534720  # i32[65536]: a byte, or length << 16 | distance
PENDING = 796864  # 66048 bytes: one block with what surrounds it
BUFFER = 862912  # 32768 bytes of history and 65536 of a block
STATE_SIZE = 961216

BLOCK_BYTES = 65535


@c_abi_export("pcc_zlib_deflate_byte")
def put_byte(s: c_ptr, value: i64) -> None:
    size: i64 = load_i64(s, PENDING_SIZE)
    store_i8(ptr_add(s, PENDING), size, value & 255)
    store_i64(s, PENDING_SIZE, size + 1)


@c_abi_export("pcc_zlib_deflate_bits")
def put_bits(s: c_ptr, value: i64, count: i64) -> None:
    bits: i64 = load_i64(s, BITS)
    hold: i64 = load_i64(s, HOLD) | value << bits
    bits += count
    while bits >= 8:
        put_byte(s, hold)
        hold = hold >> 8
        bits -= 8
    store_i64(s, HOLD, hold)
    store_i64(s, BITS, bits)


@c_abi_export("pcc_zlib_deflate_align")
def align(s: c_ptr) -> None:
    if load_i64(s, BITS) > 0:
        put_bits(s, 0, 8 - load_i64(s, BITS))


@c_abi_typed_export("pcc_zlib_deflate_length_symbol", "i64", ("i64",))
def length_symbol(length: i64) -> i64:
    """The symbol of a match's length, less 257."""
    value: i64 = length - 3
    if value < 8:
        return value
    if length == 258:
        return 28
    top: i64 = 3
    while value >> (top + 1) != 0:
        top += 1
    return 4 * (top - 2) + 4 + ((value >> (top - 2)) & 3)


@c_abi_typed_export("pcc_zlib_deflate_distance_symbol", "i64", ("i64",))
def distance_symbol(distance: i64) -> i64:
    value: i64 = distance - 1
    if value < 4:
        return value
    top: i64 = 2
    while value >> (top + 1) != 0:
        top += 1
    return 2 * (top - 1) + 2 + ((value >> (top - 1)) & 1)


@c_abi_export("pcc_zlib_deflate_symbol")
def add_symbol(s: c_ptr, length: i64, value: i64) -> None:
    """Note a byte (length 0) or a repeat of ``length`` bytes from ``value`` back."""
    count: i64 = load_i64(s, SYMBOL_COUNT)
    store_i32(s, SYMBOLS + count * 4, length << 16 | value)
    store_i64(s, SYMBOL_COUNT, count + 1)
    place: i64 = LIT_FREQ + value * 4
    if length != 0:
        place = LIT_FREQ + (257 + length_symbol(length)) * 4
        other: i64 = DIST_FREQ + distance_symbol(value) * 4
        store_i32(s, other, load_i32(s, other) + 1)
    store_i32(s, place, load_i32(s, place) + 1)


@c_abi_typed_export("pcc_zlib_deflate_insert", "i64", ("ptr", "i64"))
def insert(s: c_ptr, index: i64) -> i64:
    """Enter the three bytes at ``index`` of the buffer. The entry before."""
    data = ptr_add(s, BUFFER + index)
    word: i64 = load_i8(data, 0) & 255
    word = word | (load_i8(data, 1) & 255) << 8 | (load_i8(data, 2) & 255) << 16
    slot: i64 = HEAD + (((word * 2654435761) & 0xFFFFFFFF) >> 17) * 8
    position: i64 = load_i64(s, BASE) + index
    before: i64 = load_i64(s, slot)
    store_i64(s, PREVIOUS + (position & 32767) * 8, before)
    store_i64(s, slot, position + 1)
    return before


@c_abi_typed_export("pcc_zlib_deflate_chain", "i64", ("i64",))
def chain_steps(level: i64) -> i64:
    if level < 4:
        return 4 << (level - 1)
    return 16 << (level - 4) if level < 8 else (1024 if level == 8 else 4096)


@c_abi_typed_export("pcc_zlib_deflate_search", "i64", ("ptr", "i64", "i64", "i64", "i64"))
def search(s: c_ptr, index: i64, entry: i64, end: i64, least: i64) -> i64:
    """The longest repeat of the bytes at ``index`` that is longer than
    ``least``, as length << 16 | distance, or 0."""
    limit: i64 = end - index
    if limit > 258:
        limit = 258
    position: i64 = load_i64(s, BASE) + index
    floor: i64 = load_i64(s, FLOOR)
    far: i64 = position - (1 << load_i64(s, WBITS))
    if far > floor:
        floor = far
    level: i64 = load_i64(s, LEVEL)
    steps: i64 = chain_steps(level)
    enough: i64 = 258 if level > 7 else 8 << (level >> 1)
    here = ptr_add(s, BUFFER + index)
    best: i64 = least
    found: i64 = 0
    while entry > floor and steps > 0 and best < limit:
        other = ptr_add(s, BUFFER + index - (position - entry + 1))
        if load_i8(other, best) == load_i8(here, best):
            length: i64 = 0
            while length < limit and load_i8(other, length) == load_i8(here, length):
                length += 1
            if length > best:
                best = length
                found = length << 16 | (position - entry + 1)
                if length >= enough:
                    return found
        entry = load_i64(s, PREVIOUS + ((entry - 1) & 32767) * 8)
        steps -= 1
    return found


@c_abi_typed_export("pcc_zlib_deflate_find", "i64", ("ptr", "i64", "i64", "i64"))
def find(s: c_ptr, index: i64, end: i64, least: i64) -> i64:
    """Enter the bytes at ``index`` and look for their repeat."""
    strategy: i64 = load_i64(s, STRATEGY)
    if strategy == 2 or end - index < 3:
        return 0
    entry: i64 = insert(s, index)
    position: i64 = load_i64(s, BASE) + index
    if strategy == 3:
        entry = position if position > load_i64(s, FLOOR) else 0
    found: i64 = search(s, index, entry, end, least if least > 2 else 2)
    length: i64 = found >> 16
    # Three far bytes take more room as a repeat than as themselves.
    if length == 3 and found & 65535 > 4096 or (strategy == 1 and length < 6):
        return 0
    return found


@c_abi_export("pcc_zlib_deflate_match")
def scan(s: c_ptr) -> None:
    """The symbols of the collected block."""
    memset(ptr_add(s, LIT_FREQ), 0, CL_FREQ - LIT_FREQ)
    store_i64(s, SYMBOL_COUNT, 0)
    index: i64 = load_i64(s, START)
    end: i64 = index + load_i64(s, FILLED)
    lazy: i64 = 1 if load_i64(s, LEVEL) > 3 else 0
    held: i64 = 0  # the byte before index has no symbol yet
    pending: i64 = 0  # its repeat
    data = ptr_add(s, BUFFER)
    while index < end:
        found: i64 = find(s, index, end, pending >> 16)
        if pending != 0 and found == 0:
            length: i64 = pending >> 16
            add_symbol(s, length, pending & 65535)
            stop: i64 = index - 1 + length
            index += 1
            while index < stop:
                if end - index >= 3:
                    insert(s, index)
                index += 1
            held = 0
            pending = 0
            continue
        if held != 0:
            add_symbol(s, 0, load_i8(data, index - 1) & 255)
        index += 1
        held = 1
        pending = found
        if found != 0 and lazy == 0:
            add_symbol(s, found >> 16, found & 65535)
            stop = index - 1 + (found >> 16)
            while index < stop:
                if end - index >= 3:
                    insert(s, index)
                index += 1
            held = 0
            pending = 0
    if held != 0:
        add_symbol(s, 0, load_i8(data, end - 1) & 255)
    store_i32(s, LIT_FREQ + 1024, 1)


@c_abi_export("pcc_zlib_deflate_codes")
def assign_codes(s: c_ptr, lengths: i64, codes: i64, size: i64) -> None:
    """The codes of RFC 1951 3.2.2 for the lengths, first bit lowest."""
    code: i64 = 0
    length: i64 = 1
    while length < 16:
        index: i64 = 0
        while index < size:
            if load_i32(s, lengths + index * 4) == length:
                turned: i64 = 0
                bit: i64 = 0
                while bit < length:
                    turned = turned << 1 | (code >> bit) & 1
                    bit += 1
                store_i32(s, codes + index * 4, turned)
                code += 1
            index += 1
        code = code << 1
        length += 1


@c_abi_export("pcc_zlib_deflate_lengths")
def build_lengths(s: c_ptr, frequencies: i64, lengths: i64, codes: i64, size: i64, limit: i64) -> None:
    """The best code lengths up to ``limit`` for the frequencies, and the codes."""
    ordered = ptr_add(s, SORTED)
    work = ptr_add(s, WORK)
    counts = ptr_add(s, COUNTS)
    # A code has at least two symbols: some decoders refuse less.
    used: i64 = 0
    index: i64 = 0
    while index < size:
        store_i32(s, lengths + index * 4, 0)
        if load_i32(s, frequencies + index * 4) != 0:
            used += 1
        index += 1
    index = 0
    while used < 2:
        if load_i32(s, frequencies + index * 4) == 0:
            store_i32(s, frequencies + index * 4, 1)
            used += 1
        index += 1
    used = 0
    index = 0
    while index < size:
        entry: i64 = load_i32(s, frequencies + index * 4)
        if entry != 0:
            entry = entry << 16 | index
            place: i64 = used
            while place > 0 and load_i64(ordered, (place - 1) * 8) > entry:
                store_i64(ordered, place * 8, load_i64(ordered, (place - 1) * 8))
                place -= 1
            store_i64(ordered, place * 8, entry)
            used += 1
        index += 1
    # Moffat and Katajainen, "In-place calculation of minimum-redundancy
    # codes": the array holds weights, then parents, then depths.
    index = 0
    while index < used:
        store_i64(work, index * 8, load_i64(ordered, index * 8) >> 16)
        index += 1
    root: i64 = 0
    leaf: i64 = 0
    index = 0
    while index < used - 1:
        weight: i64 = 0
        part: i64 = 0
        while part < 2:
            if leaf >= used or (root < index and load_i64(work, root * 8) < load_i64(work, leaf * 8)):
                weight += load_i64(work, root * 8)
                store_i64(work, root * 8, index)
                root += 1
            else:
                weight += load_i64(work, leaf * 8)
                leaf += 1
            part += 1
        store_i64(work, index * 8, weight)
        index += 1
    store_i64(work, (used - 2) * 8, 0)
    index = used - 3
    while index >= 0:
        store_i64(work, index * 8, load_i64(work, load_i64(work, index * 8) * 8) + 1)
        index -= 1
    # How many codes have each length; the longest are cut to the limit.
    index = 0
    while index < 16:
        store_i32(counts, index * 4, 0)
        index += 1
    open_nodes: i64 = 1
    depth: i64 = 0
    root = used - 2
    while open_nodes > 0:
        inner: i64 = 0
        while root >= 0 and load_i64(work, root * 8) == depth:
            inner += 1
            root -= 1
        place = (depth if depth < limit else limit) * 4
        store_i32(counts, place, load_i32(counts, place) + open_nodes - inner)
        open_nodes = 2 * inner
        depth += 1
    total: i64 = 0
    index = 1
    while index <= limit:
        total += load_i32(counts, index * 4) << (limit - index)
        index += 1
    while total > 1 << limit:
        # Take one of the longest codes and hang it beside a shorter one.
        store_i32(counts, limit * 4, load_i32(counts, limit * 4) - 1)
        index = limit - 1
        while load_i32(counts, index * 4) == 0:
            index -= 1
        store_i32(counts, index * 4, load_i32(counts, index * 4) - 1)
        store_i32(counts, index * 4 + 4, load_i32(counts, index * 4 + 4) + 2)
        total -= 1
    place = 0
    index = limit
    while index > 0:
        entry = load_i32(counts, index * 4)
        while entry > 0:
            store_i32(s, lengths + (load_i64(ordered, place * 8) & 65535) * 4, index)
            place += 1
            entry -= 1
        index -= 1
    assign_codes(s, lengths, codes, size)


@c_abi_export("pcc_zlib_deflate_fixed_codes")
def fixed_codes(s: c_ptr) -> None:
    index: i64 = 0
    while index < 288:
        store_i32(s, LIT_LEN + index * 4, 8 if index < 144 else (9 if index < 256 else (7 if index < 280 else 8)))
        index += 1
    index = 0
    while index < 32:
        store_i32(s, DIST_LEN + index * 4, 5)
        index += 1
    assign_codes(s, LIT_LEN, LIT_CODE, 288)
    assign_codes(s, DIST_LEN, DIST_CODE, 32)


@c_abi_typed_export("pcc_zlib_deflate_last_used", "i64", ("ptr", "i64", "i64", "i64"))
def last_used(s: c_ptr, lengths: i64, size: i64, least: i64) -> i64:
    while size > least and load_i32(s, lengths + (size - 1) * 4) == 0:
        size -= 1
    return size


@c_abi_typed_export("pcc_zlib_deflate_runs", "i64", ("ptr", "i64", "i64"))
def code_length_runs(s: c_ptr, literals: i64, distances: i64) -> i64:
    """The code lengths as runs (RFC 1951 3.2.7). How many there are."""
    memset(ptr_add(s, CL_FREQ), 0, 128)
    count: i64 = 0
    index: i64 = 0
    total: i64 = literals + distances
    while index < total:
        value: i64 = load_i32(s, LIT_LEN + index * 4 if index < literals else DIST_LEN + (index - literals) * 4)
        run: i64 = 1
        while index + run < total and run < 138 and value == load_i32(
                s, LIT_LEN + (index + run) * 4 if index + run < literals else DIST_LEN + (index + run - literals) * 4):
            run += 1
        symbol: i64 = value
        extra: i64 = 0
        if value == 0 and run >= 3:
            symbol = 18 if run > 10 else 17
            extra = run - 11 if run > 10 else run - 3
        else:
            run = 1
            back: i64 = index - 1
            if value != 0 and back >= 0 and value == load_i32(
                    s, LIT_LEN + back * 4 if back < literals else DIST_LEN + (back - literals) * 4):
                while index + run < total and run < 6 and value == load_i32(
                        s, LIT_LEN + (index + run) * 4 if index + run < literals else DIST_LEN + (index + run - literals) * 4):
                    run += 1
                if run >= 3:
                    symbol = 16
                    extra = run - 3
                else:
                    run = 1
        store_i32(s, RUNS + count * 4, extra << 8 | symbol)
        store_i32(s, CL_FREQ + symbol * 4, load_i32(s, CL_FREQ + symbol * 4) + 1)
        count += 1
        index += run
    return count


@c_abi_typed_export("pcc_zlib_deflate_cost", "i64", ("ptr",))
def symbols_cost(s: c_ptr) -> i64:
    """The bits of the block's symbols in the current codes."""
    bits: i64 = 0
    extra = global_addr("pcc_zlib_length_extra")
    index: i64 = 0
    while index < 286:
        size: i64 = load_i32(s, LIT_LEN + index * 4)
        if index > 256:
            size += load_i64(extra, (index - 257) * 8)
        bits += load_i32(s, LIT_FREQ + index * 4) * size
        index += 1
    extra = global_addr("pcc_zlib_distance_extra")
    index = 0
    while index < 30:
        bits += load_i32(s, DIST_FREQ + index * 4) * (load_i32(s, DIST_LEN + index * 4) + load_i64(extra, index * 8))
        index += 1
    return bits


@c_abi_export("pcc_zlib_deflate_write")
def write_symbols(s: c_ptr) -> None:
    count: i64 = load_i64(s, SYMBOL_COUNT)
    index: i64 = 0
    while index < count:
        value: i64 = load_i32(s, SYMBOLS + index * 4)
        length: i64 = value >> 16
        value = value & 65535
        if length == 0:
            put_bits(s, load_i32(s, LIT_CODE + value * 4), load_i32(s, LIT_LEN + value * 4))
        else:
            symbol: i64 = length_symbol(length)
            put_bits(s, load_i32(s, LIT_CODE + (257 + symbol) * 4), load_i32(s, LIT_LEN + (257 + symbol) * 4))
            put_bits(s, length - load_i64(global_addr("pcc_zlib_length_base"), symbol * 8),
                     load_i64(global_addr("pcc_zlib_length_extra"), symbol * 8))
            symbol = distance_symbol(value)
            put_bits(s, load_i32(s, DIST_CODE + symbol * 4), load_i32(s, DIST_LEN + symbol * 4))
            put_bits(s, value - load_i64(global_addr("pcc_zlib_distance_base"), symbol * 8),
                     load_i64(global_addr("pcc_zlib_distance_extra"), symbol * 8))
        index += 1
    put_bits(s, load_i32(s, LIT_CODE + 1024), load_i32(s, LIT_LEN + 1024))


@c_abi_export("pcc_zlib_deflate_stored")
def write_stored(s: c_ptr, last: i64, size: i64) -> None:
    put_bits(s, last, 3)
    align(s)
    put_bits(s, size, 16)
    put_bits(s, size ^ 65535, 16)
    pending: i64 = load_i64(s, PENDING_SIZE)
    memcpy(ptr_add(s, PENDING + pending), ptr_add(s, BUFFER + load_i64(s, START)), size)
    store_i64(s, PENDING_SIZE, pending + size)


@c_abi_export("pcc_zlib_deflate_block")
def write_block(s: c_ptr, last: i64) -> None:
    """Write the collected block in its smallest form and keep its end as history."""
    size: i64 = load_i64(s, FILLED)
    stored: i64 = ((0 - load_i64(s, BITS) - 3) & 7) + 32 + size * 8
    if load_i64(s, LEVEL) == 0:
        write_stored(s, last, size)
    else:
        scan(s)
        fixed_codes(s)
        fixed: i64 = symbols_cost(s)
        dynamic: i64 = fixed + 1
        literals: i64 = 0
        distances: i64 = 0
        runs: i64 = 0
        orders: i64 = 19
        order = global_addr("pcc_zlib_code_order")
        index: i64 = 0
        if load_i64(s, STRATEGY) != 4 and size > 0:
            build_lengths(s, LIT_FREQ, LIT_LEN, LIT_CODE, 286, 15)
            build_lengths(s, DIST_FREQ, DIST_LEN, DIST_CODE, 30, 15)
            literals = last_used(s, LIT_LEN, 286, 257)
            distances = last_used(s, DIST_LEN, 30, 1)
            runs = code_length_runs(s, literals, distances)
            build_lengths(s, CL_FREQ, CL_LEN, CL_CODE, 19, 7)
            while orders > 4 and load_i32(s, CL_LEN + load_i64(order, (orders - 1) * 8) * 4) == 0:
                orders -= 1
            dynamic = 14 + orders * 3 + symbols_cost(s)
            while index < 19:
                extra: i64 = 0 if index < 16 else (2 if index == 16 else (3 if index == 17 else 7))
                dynamic += load_i32(s, CL_FREQ + index * 4) * (load_i32(s, CL_LEN + index * 4) + extra)
                index += 1
        if stored <= dynamic and stored <= fixed:
            write_stored(s, last, size)
        elif fixed <= dynamic:
            fixed_codes(s)
            put_bits(s, last | 2, 3)
            write_symbols(s)
        else:
            put_bits(s, last | 4, 3)
            put_bits(s, literals - 257, 5)
            put_bits(s, distances - 1, 5)
            put_bits(s, orders - 4, 4)
            index = 0
            while index < orders:
                put_bits(s, load_i32(s, CL_LEN + load_i64(order, index * 8) * 4), 3)
                index += 1
            index = 0
            while index < runs:
                symbol: i64 = load_i32(s, RUNS + index * 4)
                extra = symbol >> 8
                symbol = symbol & 255
                put_bits(s, load_i32(s, CL_CODE + symbol * 4), load_i32(s, CL_LEN + symbol * 4))
                if symbol > 15:
                    put_bits(s, extra, 2 if symbol == 16 else (3 if symbol == 17 else 7))
                index += 1
            write_symbols(s)
    end: i64 = load_i64(s, START) + size
    kept: i64 = end if end < 32768 else 32768
    memmove(ptr_add(s, BUFFER), ptr_add(s, BUFFER + end - kept), kept)
    store_i64(s, BASE, load_i64(s, BASE) + end - kept)
    store_i64(s, START, kept)
    store_i64(s, FILLED, 0)


@c_abi_export("pcc_zlib_deflate_header")
def write_header(stream: c_ptr, s: c_ptr) -> None:
    wrap: i64 = load_i64(s, WRAP)
    level: i64 = load_i64(s, LEVEL)
    quick: i64 = 1 if load_i64(s, STRATEGY) > 1 or level < 2 else 0
    index: i64 = 0
    if wrap == 1:
        speed: i64 = 0 if quick != 0 else (1 if level < 6 else (2 if level == 6 else 3))
        word: i64 = (8 + (load_i64(s, WBITS) - 8 << 4)) << 8 | speed << 6
        if load_i64(s, DICTIONARY) != 0:
            word = word | 32
        word += 31 - word % 31
        put_byte(s, word >> 8)
        put_byte(s, word)
        if load_i64(s, DICTIONARY) != 0:
            while index < 4:
                put_byte(s, load_i64(s, CHECK) >> (24 - index * 8))
                index += 1
        store_i64(s, CHECK, 1)
    elif wrap == 2:
        put_byte(s, 31)
        put_byte(s, 139)
        put_byte(s, 8)
        while index < 5:
            put_byte(s, 0)
            index += 1
        put_byte(s, 2 if level == 9 else (4 if quick != 0 else 0))
        put_byte(s, 10 if load_i8(target_sys_platform(), 0) == 119 else 3)
        store_i64(s, CHECK, 0)
    store_i64(stream, ADLER, load_i64(s, CHECK))
    store_i64(s, STATUS, 1)


@c_abi_export("pcc_zlib_deflate_trailer")
def write_trailer(s: c_ptr) -> None:
    align(s)
    wrap: i64 = load_i64(s, WRAP)
    check: i64 = load_i64(s, CHECK)
    index: i64 = 0
    while index < 4 and wrap != 0:
        put_byte(s, check >> (24 - index * 8) if wrap == 1 else check >> (index * 8))
        index += 1
    index = 0
    while index < 4 and wrap == 2:
        put_byte(s, load_i64(s, TOTAL) >> (index * 8))
        index += 1
    store_i64(s, STATUS, 2)


@c_abi_typed_export("pcc_zlib_deflate_drain", "i64", ("ptr", "ptr"))
def drain(stream: c_ptr, s: c_ptr) -> i64:
    """Hand out what is written. 0 when the room ends before it does."""
    done: i64 = load_i64(s, PENDING_DONE)
    part: i64 = load_i64(s, PENDING_SIZE) - done
    room: i64 = load_i32(stream, AVAIL_OUT) & 0xFFFFFFFF
    left: i64 = part - room if part > room else 0
    part -= left
    if part > 0:
        output = load_ptr(stream, NEXT_OUT)
        memcpy(output, ptr_add(s, PENDING + done), part)
        store_ptr(stream, NEXT_OUT, ptr_add(output, part))
        store_i32(stream, AVAIL_OUT, room - part)
        store_i64(stream, TOTAL_OUT, load_i64(stream, TOTAL_OUT) + part)
    if left > 0:
        store_i64(s, PENDING_DONE, done + part)
        return 0
    store_i64(s, PENDING_DONE, 0)
    store_i64(s, PENDING_SIZE, 0)
    return 1


@c_abi_export("pcc_zlib_deflate_collect")
def collect(stream: c_ptr, s: c_ptr) -> None:
    """Take input into the block, as much as fits."""
    filled: i64 = load_i64(s, FILLED)
    part: i64 = load_i32(stream, AVAIL_IN) & 0xFFFFFFFF
    left: i64 = part
    if part > BLOCK_BYTES - filled:
        part = BLOCK_BYTES - filled
    if part == 0:
        return
    data = load_ptr(stream, NEXT_IN)
    memcpy(ptr_add(s, BUFFER + load_i64(s, START) + filled), data, part)
    store_i64(s, FILLED, filled + part)
    if load_i64(s, WRAP) == 1:
        store_i64(s, CHECK, adler32_update(load_i64(s, CHECK), data, part))
    elif load_i64(s, WRAP) == 2:
        store_i64(s, CHECK, crc32_update(load_i64(s, CHECK), data, part))
    store_i64(stream, ADLER, load_i64(s, CHECK))
    store_i64(s, TOTAL, load_i64(s, TOTAL) + part)
    store_i64(s, FLUSHED, 0)
    store_ptr(stream, NEXT_IN, ptr_add(data, part))
    store_i32(stream, AVAIL_IN, left - part)
    store_i64(stream, TOTAL_IN, load_i64(stream, TOTAL_IN) + part)


@c_abi_export("pcc_zlib_deflate_mark")
def write_mark(s: c_ptr, flush: i64) -> None:
    """End the block and write what tells a reader so."""
    if load_i64(s, FILLED) > 0:
        write_block(s, 0)
    if flush == 1:
        # An empty block in the fixed codes pushes all bits of the last one out.
        put_bits(s, 2, 10)
    elif flush < 4:
        put_bits(s, 0, 3)
        align(s)
        put_bits(s, 0, 16)
        put_bits(s, 65535, 16)
        if flush == 3:
            store_i64(s, FLOOR, load_i64(s, BASE) + load_i64(s, START))
    store_i64(s, FLUSHED, flush)


@c_abi_typed_export("pcc_zlib_deflate", "i32", ("ptr", "i32"))
def deflate(stream: c_ptr, flush: i64) -> i64:
    if ptr_is_null(stream) or flush < 0 or flush > 5:
        return -2
    s = load_ptr(stream, STATE)
    if ptr_is_null(s) or ptr_is_null(load_ptr(stream, NEXT_OUT)):
        return -2
    given: i64 = load_i32(stream, AVAIL_IN) & 0xFFFFFFFF
    room: i64 = load_i32(stream, AVAIL_OUT) & 0xFFFFFFFF
    if ptr_is_null(load_ptr(stream, NEXT_IN)) and given != 0:
        return -2
    if load_i64(s, STATUS) == 2:
        if flush != 4:
            return -2
        if given != 0:
            return -5
    if room == 0:
        return -5
    if load_i64(s, STATUS) == 0:
        write_header(stream, s)
    while drain(stream, s) != 0:
        if load_i64(s, STATUS) == 2:
            return 1
        collect(stream, s)
        if load_i32(stream, AVAIL_IN) != 0:
            write_block(s, 0)
        elif flush == 4:
            write_block(s, 1)
            write_trailer(s)
        elif flush != 0 and load_i64(s, FLUSHED) < flush:
            write_mark(s, flush)
        else:
            if given == 0 and room == load_i32(stream, AVAIL_OUT) & 0xFFFFFFFF:
                return -5
            return 0
    return 0


@c_abi_typed_export("pcc_zlib_deflate_init", "i32", ("ptr", "i32", "i32", "i32", "i32", "i32", "ptr", "i32"))
def deflate_init(stream: c_ptr, level: i64, method: i64, window_bits: i64, memory: i64, strategy: i64,
                 _version: c_ptr, _size: i64) -> i64:
    if ptr_is_null(stream):
        return -2
    store_ptr(stream, MSG, null())
    wrap: i64 = 1
    bits: i64 = window_bits
    if bits < 0:
        if bits < -15:
            return -2
        wrap = 0
        bits = 0 - bits
    elif bits > 15:
        wrap = 2
        bits -= 16
    if level == -1:
        level = 6
    if memory < 1 or memory > 9 or method != 8 or bits < 8 or bits > 15 or (bits == 8 and wrap != 1):
        return -2
    if level < 0 or level > 9 or strategy < 0 or strategy > 4:
        return -2
    s = calloc(1, STATE_SIZE)
    if ptr_is_null(s):
        return -4
    store_i64(s, WRAP, wrap)
    store_i64(s, LEVEL, level)
    store_i64(s, STRATEGY, strategy)
    store_i64(s, WBITS, bits if bits > 8 else 9)
    store_i64(s, CHECK, 1 if wrap == 1 else 0)
    store_ptr(stream, STATE, s)
    store_i64(stream, TOTAL_IN, 0)
    store_i64(stream, TOTAL_OUT, 0)
    store_i64(stream, ADLER, load_i64(s, CHECK))
    return 0


@c_abi_typed_export("pcc_zlib_deflate_end", "i32", ("ptr",))
def deflate_end(stream: c_ptr) -> i64:
    s = load_ptr(stream, STATE)
    if ptr_is_null(s):
        return -2
    status: i64 = load_i64(s, STATUS)
    free(s)
    store_ptr(stream, STATE, null())
    return -3 if status == 1 else 0


@c_abi_typed_export("pcc_zlib_deflate_copy", "i64", ("ptr", "ptr"))
def deflate_copy(target: c_ptr, source: c_ptr) -> i64:
    s = load_ptr(source, STATE)
    if ptr_is_null(s):
        return -2
    copy = malloc(STATE_SIZE)
    if ptr_is_null(copy):
        return -4
    memcpy(copy, s, STATE_SIZE)
    memcpy(target, source, 112)
    store_ptr(target, STATE, copy)
    return 0


@c_abi_typed_export("pcc_zlib_deflate_set_dictionary", "i32", ("ptr", "ptr", "i32"))
def deflate_set_dictionary(stream: c_ptr, data: c_ptr, length: i64) -> i64:
    s = load_ptr(stream, STATE)
    if ptr_is_null(s) or ptr_is_null(data):
        return -2
    wrap: i64 = load_i64(s, WRAP)
    if wrap == 2 or (wrap == 1 and load_i64(s, STATUS) != 0) or load_i64(s, FILLED) != 0:
        return -2
    size: i64 = length & 0xFFFFFFFF
    if wrap == 1:
        store_i64(s, CHECK, adler32_update(load_i64(s, CHECK), data, size))
        store_i64(stream, ADLER, load_i64(s, CHECK))
        store_i64(s, DICTIONARY, 1)
    kept: i64 = size if size < 32768 else 32768
    # The history starts again with the dictionary.
    base: i64 = load_i64(s, BASE) + load_i64(s, START)
    store_i64(s, BASE, base)
    store_i64(s, FLOOR, base)
    store_i64(s, START, kept)
    memcpy(ptr_add(s, BUFFER), ptr_add(data, size - kept), kept)
    index: i64 = 0
    while index + 3 <= kept:
        insert(s, index)
        index += 1
    return 0


@c_abi_typed_export("pcc_zlib_adler32_combine", "i64", ("i64", "i64", "i64"))
def adler32_combine(first: i64, second: i64, size: i64) -> i64:
    rest: i64 = size % 65521
    low: i64 = (first & 65535) + (second & 65535) + 65520
    high: i64 = rest * (first & 65535) % 65521
    high += (first >> 16 & 65535) + (second >> 16 & 65535) + 65521 - rest
    return high % 65521 << 16 | low % 65521


@c_abi_typed_export("pcc_zlib_crc32_product", "i64", ("i64", "i64"))
def crc32_product(first: i64, second: i64) -> i64:
    """The product of two polynomials modulo the CRC's; bit 31 is x to the 0."""
    product: i64 = 0
    bit: i64 = 1 << 31
    while bit != 0:
        if first & bit:
            product = product ^ second
        second = second >> 1 ^ 0xEDB88320 if second & 1 else second >> 1
        bit = bit >> 1
    return product


@c_abi_typed_export("pcc_zlib_crc32_combine", "i64", ("i64", "i64", "i64"))
def crc32_combine(first: i64, second: i64, size: i64) -> i64:
    """Move the first checksum over ``size`` bytes, that is, times x to the 8 * size."""
    power: i64 = 1 << 23
    moved: i64 = first & 0xFFFFFFFF
    while size > 0:
        if size & 1:
            moved = crc32_product(power, moved)
        power = crc32_product(power, power)
        size = size >> 1
    return moved ^ second & 0xFFFFFFFF


# For callers that lend their buffers for one call at a time: 64-bit numbers, and between two steps the
# stream, 112 bytes of the caller, holds no address of a buffer.

@c_abi_typed_export("pcc_zlib_deflate_open", "i64", ("ptr", "i64", "i64", "i64", "i64"))
def deflate_open(stream: c_ptr, window_bits: i64, level: i64, memory: i64, strategy: i64) -> i64:
    """Tie memory to a stream that is zero. `pcc_zlib_deflate_close` gives it back."""
    return deflate_init(stream, level, 8, window_bits, memory, strategy, null(), 112)


@c_abi_typed_export("pcc_zlib_deflate_step", "i64", ("ptr", "ptr", "i64", "ptr", "i64", "i64"))
def deflate_step(stream: c_ptr, source: c_ptr, size: i64, out: c_ptr, room: i64, flush: i64) -> i64:
    """Take bytes of `source` and write some to `out`. `pcc_zlib_left` tells how much of both is left."""
    if size < 0 or room < 0 or size > 0x7FFFFFFF or room > 0x7FFFFFFF:
        return -2
    store_ptr(stream, NEXT_IN, source)
    store_i32(stream, AVAIL_IN, size)
    store_ptr(stream, NEXT_OUT, out)
    store_i32(stream, AVAIL_OUT, room)
    result: i64 = deflate(stream, flush)
    store_ptr(stream, NEXT_IN, null())
    store_ptr(stream, NEXT_OUT, null())
    return result


@c_abi_typed_export("pcc_zlib_deflate_close", "i64", ("ptr",))
def deflate_close(stream: c_ptr) -> i64:
    return deflate_end(stream)


@c_abi_typed_export("pcc_zlib_deflate_dictionary", "i64", ("ptr", "ptr", "i64"))
def deflate_dictionary(stream: c_ptr, data: c_ptr, size: i64) -> i64:
    return deflate_set_dictionary(stream, data, size)


@c_abi_typed_export("pcc_zlib_deflate_function", "ptr", ("i64",))
def function_table(number: i64) -> c_ptr:
    """The functions in the order in which zlib.py asks for them."""
    if number == 0:
        return function_addr("pcc_zlib_deflate_init")
    if number == 1:
        return function_addr("pcc_zlib_deflate")
    if number == 2:
        return function_addr("pcc_zlib_deflate_end")
    if number == 3:
        return function_addr("pcc_zlib_deflate_copy")
    if number == 4:
        return function_addr("pcc_zlib_deflate_set_dictionary")
    if number == 5:
        return function_addr("pcc_zlib_adler32_combine")
    if number == 6:
        return function_addr("pcc_zlib_crc32_combine")
    return null()
