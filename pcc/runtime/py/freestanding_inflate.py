"""The decompressing half of a zlib for systems without one: Windows and wasm64.

The functions have the C signatures, results and messages of zlib's inflate,
under names of their own, so that a program may still link the real library.
``zlib.py`` calls them where it finds no libz. A stream may stop after any
byte of its input or output: nothing is taken from the input before a whole
field or code is there.
"""
from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_int64, c_ptr, extern
from pcc.unsafe import (
    calloc, cstr, define_global_i64_array, free, function_addr, global_addr, load_i8, load_i32, load_i64, load_ptr, malloc,
    memcpy, null, ptr_add, ptr_is_null, stack_alloc, store_i8, store_i32, store_i64, store_ptr,
)

__pcc_freestanding__ = True

crc32_update = extern("pcc_zlib_crc32_update", (c_int64, c_ptr, c_int64), c_int64)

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

MODE = 0
WRAP = 8  # 1 zlib, 2 gzip, 3 either
WBITS = 16
FLAGS = 24  # of a gzip header; -1 for another container
CHECK = 32
TOTAL = 40
HOLD = 48
BITS = 56
LAST = 64
LENGTH = 72
OFFSET = 80
KNOWN = 88  # the dictionary is set
WNEXT = 96
WHAVE = 104
NLEN = 112
NDIST = 120
NCODE = 128
HAVE = 136
DMAX = 144
HEADER_CRC = 152
LMAX = 160
DMAXBITS = 168
LENS = 192  # i32[320]
LCOUNT = 1472  # i32[16]
LSYMBOL = 1536  # i32[288]
DCOUNT = 2688  # i32[16]
DSYMBOL = 2752  # i32[32]
LFAST = 2880  # i32[512]: length << 16 | symbol
DFAST = 4928  # i32[512]
WINDOW = 6976  # the last 32768 bytes of output, a ring
STATE_SIZE = 39744

M_HEAD = 0
M_GZIP = 1
M_EXTRA_LENGTH = 2
M_EXTRA = 3
M_NAME = 4
M_COMMENT = 5
M_HEADER_CRC = 6
M_DICTIONARY_ID = 7
M_DICTIONARY = 8
M_BLOCK = 9
M_STORED = 10
M_COPY = 11
M_TABLE = 12
M_LENGTH_CODES = 13
M_CODES = 14
M_SYMBOL = 15
M_LENGTH_EXTRA = 16
M_DISTANCE = 17
M_DISTANCE_EXTRA = 18
M_MATCH = 19
M_CHECK = 20
M_SIZE = 21
M_DONE = 22
M_BAD = 23

define_global_i64_array(
    "pcc_zlib_length_base", 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115,
    131, 163, 195, 227, 258)
define_global_i64_array(
    "pcc_zlib_length_extra", 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0)
define_global_i64_array(
    "pcc_zlib_distance_base", 1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537,
    2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577)
define_global_i64_array(
    "pcc_zlib_distance_extra", 0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12,
    13, 13)
define_global_i64_array("pcc_zlib_code_order", 16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15)


@c_abi_typed_export("pcc_zlib_version", "ptr", ())
def version() -> c_ptr:
    return cstr("1.3.1")


@c_abi_typed_export("pcc_zlib_adler32_update", "i64", ("i64", "ptr", "i64"))
def adler32_update(value: i64, data: c_ptr, size: i64) -> i64:
    low: i64 = value & 65535
    high: i64 = (value >> 16) & 65535
    index: i64 = 0
    while index < size:
        stop: i64 = index + 5552
        if stop > size:
            stop = size
        while index < stop:
            low += load_i8(data, index) & 255
            high += low
            index += 1
        low = low % 65521
        high = high % 65521
    return high << 16 | low


@c_abi_typed_export("pcc_zlib_crc32", "i64", ("i64", "ptr", "i32"))
def crc32(value: i64, data: c_ptr, size: i64) -> i64:
    return crc32_update(value, data, size & 0xFFFFFFFF)


@c_abi_typed_export("pcc_zlib_adler32", "i64", ("i64", "ptr", "i32"))
def adler32(value: i64, data: c_ptr, size: i64) -> i64:
    return adler32_update(value, data, size & 0xFFFFFFFF)


@c_abi_typed_export("pcc_zlib_inflate_need", "i64", ("ptr", "ptr", "i64"))
def need(stream: c_ptr, s: c_ptr, count: i64) -> i64:
    """1 when ``count`` bits are held; 0 when the input ends before."""
    bits: i64 = load_i64(s, BITS)
    if bits >= count:
        return 1
    left: i64 = load_i32(stream, AVAIL_IN) & 0xFFFFFFFF
    data = load_ptr(stream, NEXT_IN)
    hold: i64 = load_i64(s, HOLD)
    taken: i64 = 0
    while bits < count and taken < left:
        hold = hold | (load_i8(data, taken) & 255) << bits
        bits += 8
        taken += 1
    store_i64(s, HOLD, hold)
    store_i64(s, BITS, bits)
    store_i32(stream, AVAIL_IN, left - taken)
    store_ptr(stream, NEXT_IN, ptr_add(data, taken))
    if bits >= count:
        return 1
    return 0


@c_abi_typed_export("pcc_zlib_inflate_take", "i64", ("ptr", "i64"))
def take(s: c_ptr, count: i64) -> i64:
    """The next ``count`` bits, which are held."""
    hold: i64 = load_i64(s, HOLD)
    store_i64(s, HOLD, hold >> count)
    store_i64(s, BITS, load_i64(s, BITS) - count)
    return hold & ((1 << count) - 1)


@c_abi_typed_export("pcc_zlib_inflate_build", "i64", ("ptr", "i64", "i64", "i64", "i64", "i64"))
def build(s: c_ptr, lengths: i64, size: i64, counts: i64, symbols: i64, code_lengths: i64) -> i64:
    """Decoding tables for the codes whose lengths are at ``lengths``. The
    longest length, or -1 for lengths that are no prefix code."""
    count = ptr_add(s, counts)
    symbol = ptr_add(s, symbols)
    fast = ptr_add(s, LFAST if counts == LCOUNT else DFAST)
    index: i64 = 0
    while index < 16:
        store_i32(count, index * 4, 0)
        index += 1
    index = 0
    while index < 512:
        store_i32(fast, index * 4, 0)
        index += 1
    index = 0
    while index < size:
        place: i64 = load_i32(s, lengths + index * 4) * 4
        store_i32(count, place, load_i32(count, place) + 1)
        index += 1
    store_i32(count, 0, 0)
    longest: i64 = 15
    while longest > 0 and load_i32(count, longest * 4) == 0:
        longest -= 1
    if longest == 0:
        return 0
    left: i64 = 1
    length: i64 = 1
    while length < 16:
        left = left * 2 - load_i32(count, length * 4)
        if left < 0:
            return -1
        length += 1
    if left > 0 and (code_lengths != 0 or longest != 1):
        return -1
    # Symbols in the order of their codes, and the short codes by their bits.
    code: i64 = 0
    done: i64 = 0
    length = 1
    while length <= longest:
        index = 0
        while index < size:
            if load_i32(s, lengths + index * 4) == length:
                store_i32(symbol, done * 4, index)
                done += 1
                if length <= 9:
                    turned: i64 = 0
                    bit: i64 = 0
                    while bit < length:
                        turned = turned | ((code >> bit) & 1) << (length - 1 - bit)
                        bit += 1
                    while turned < 512:
                        store_i32(fast, turned * 4, length << 16 | index)
                        turned += 1 << length
                code += 1
            index += 1
        code = code << 1
        length += 1
    return longest


@c_abi_typed_export("pcc_zlib_inflate_decode", "i64", ("ptr", "ptr", "i64"))
def decode(stream: c_ptr, s: c_ptr, distance: i64) -> i64:
    """The next symbol; -1 when the input ends first, -2 for no code."""
    fast = ptr_add(s, DFAST if distance != 0 else LFAST)
    longest: i64 = load_i64(s, DMAXBITS if distance != 0 else LMAX)
    while True:
        bits: i64 = load_i64(s, BITS)
        hold: i64 = load_i64(s, HOLD)
        entry: i64 = load_i32(fast, (hold & 511) * 4)
        if entry != 0:
            size: i64 = entry >> 16
            if size <= bits:
                store_i64(s, HOLD, hold >> size)
                store_i64(s, BITS, bits - size)
                return entry & 65535
        elif bits > 0:
            count = ptr_add(s, DCOUNT if distance != 0 else LCOUNT)
            code: i64 = 0
            first: i64 = 0
            index: i64 = 0
            length: i64 = 1
            while length <= longest and length <= bits:
                code = code | (hold >> (length - 1)) & 1
                here: i64 = load_i32(count, length * 4)
                if code - here < first:
                    store_i64(s, HOLD, hold >> length)
                    store_i64(s, BITS, bits - length)
                    return load_i32(s, (DSYMBOL if distance != 0 else LSYMBOL) + (index + code - first) * 4)
                index += here
                first = (first + here) << 1
                code = code << 1
                length += 1
            if bits >= longest:
                return -2
        if need(stream, s, bits + 1) == 0:
            return -1


@c_abi_export("pcc_zlib_inflate_bad")
def bad(stream: c_ptr, s: c_ptr, text: c_ptr) -> None:
    store_ptr(stream, MSG, text)
    store_i64(s, MODE, M_BAD)


@c_abi_typed_export("pcc_zlib_inflate_header_byte", "i64", ("ptr", "ptr"))
def header_byte(stream: c_ptr, s: c_ptr) -> i64:
    """The next byte of a gzip header, or -1."""
    if need(stream, s, 8) == 0:
        return -1
    value: i64 = take(s, 8)
    if load_i64(s, FLAGS) & 0x0200:
        byte = stack_alloc(8)
        store_i8(byte, 0, value)
        store_i64(s, HEADER_CRC, crc32_update(load_i64(s, HEADER_CRC), byte, 1))
    return value


@c_abi_typed_export("pcc_zlib_inflate_fixed_header", "i64", ("ptr", "ptr"))
def container(stream: c_ptr, s: c_ptr) -> i64:
    """Read the start of the stream. 0 when the input ends first."""
    wrap: i64 = load_i64(s, WRAP)
    if wrap == 0:
        store_i64(s, MODE, M_BLOCK)
        return 1
    if need(stream, s, 16) == 0:
        return 0
    word: i64 = load_i64(s, HOLD) & 65535
    if wrap & 2 and word == 0x8B1F:
        take(s, 16)
        if load_i64(s, WBITS) == 0:
            store_i64(s, WBITS, 15)
        store_i64(s, CHECK, 0)
        store_i64(s, WRAP, 2)
        store_i64(s, FLAGS, 0)
        store_i64(s, HAVE, 0)
        store_i64(s, MODE, M_GZIP)
        return 1
    store_i64(s, FLAGS, -1)
    if wrap & 1 == 0 or (((word & 255) << 8) + (word >> 8)) % 31 != 0:
        bad(stream, s, cstr("incorrect header check"))
        return 1
    if word & 15 != 8:
        bad(stream, s, cstr("unknown compression method"))
        return 1
    size: i64 = ((word >> 4) & 15) + 8
    if load_i64(s, WBITS) == 0:
        store_i64(s, WBITS, size)
    if size > 15 or size > load_i64(s, WBITS):
        bad(stream, s, cstr("invalid window size"))
        return 1
    take(s, 16)
    store_i64(s, WRAP, 1)
    store_i64(s, DMAX, 1 << size)
    store_i64(s, CHECK, 1)
    store_i64(stream, ADLER, 1)
    store_i64(s, MODE, M_DICTIONARY_ID if word & 0x2000 else M_BLOCK)
    return 1


@c_abi_typed_export("pcc_zlib_inflate_gzip_header", "i64", ("ptr", "ptr"))
def gzip_header(stream: c_ptr, s: c_ptr) -> i64:
    """Read one part of a gzip header. 0 when the input ends first."""
    mode: i64 = load_i64(s, MODE)
    if mode == M_GZIP:
        # The method, the flags, four bytes of time, the level and the system.
        if load_i64(s, HAVE) == 0:
            if need(stream, s, 16) == 0:
                return 0
            word: i64 = load_i64(s, HOLD) & 65535
            if word & 255 != 8:
                bad(stream, s, cstr("unknown compression method"))
                return 1
            if word & 0xE000:
                bad(stream, s, cstr("unknown header flags set"))
                return 1
            store_i64(s, FLAGS, word)
            store_i64(s, HEADER_CRC, 0)
            if word & 0x0200:
                start = ptr_add(s, HEADER_CRC)
                store_i64(start, 0, 0x8B1F)
                store_i64(start, 0, crc32_update(0, start, 2))
            header_byte(stream, s)
            header_byte(stream, s)
            store_i64(s, HAVE, 2)
        while load_i64(s, HAVE) < 8:
            if header_byte(stream, s) < 0:
                return 0
            store_i64(s, HAVE, load_i64(s, HAVE) + 1)
        store_i64(s, HAVE, 0)
        store_i64(s, LENGTH, 0)
        store_i64(s, MODE, M_EXTRA_LENGTH)
        return 1
    flags: i64 = load_i64(s, FLAGS)
    if mode == M_EXTRA_LENGTH:
        if flags & 0x0400:
            while load_i64(s, HAVE) < 2:
                value: i64 = header_byte(stream, s)
                if value < 0:
                    return 0
                store_i64(s, LENGTH, load_i64(s, LENGTH) | value << (load_i64(s, HAVE) * 8))
                store_i64(s, HAVE, load_i64(s, HAVE) + 1)
        store_i64(s, MODE, M_EXTRA)
        return 1
    if mode == M_EXTRA:
        while load_i64(s, LENGTH) > 0:
            if header_byte(stream, s) < 0:
                return 0
            store_i64(s, LENGTH, load_i64(s, LENGTH) - 1)
        store_i64(s, MODE, M_NAME)
        return 1
    if mode == M_NAME or mode == M_COMMENT:
        if flags & (0x0800 if mode == M_NAME else 0x1000):
            value = 1
            while value != 0:
                value = header_byte(stream, s)
                if value < 0:
                    return 0
        store_i64(s, MODE, mode + 1)
        return 1
    if flags & 0x0200:
        if need(stream, s, 16) == 0:
            return 0
        if load_i64(s, HOLD) & 65535 != load_i64(s, HEADER_CRC) & 65535:
            bad(stream, s, cstr("header crc mismatch"))
            return 1
        take(s, 16)
    store_i64(s, CHECK, 0)
    store_i64(stream, ADLER, 0)
    store_i64(s, MODE, M_BLOCK)
    return 1


@c_abi_typed_export("pcc_zlib_inflate_block", "i64", ("ptr", "ptr"))
def block_start(stream: c_ptr, s: c_ptr) -> i64:
    """Read a block's header or the description of its codes."""
    mode: i64 = load_i64(s, MODE)
    index: i64 = 0
    if mode == M_BLOCK:
        if load_i64(s, LAST) != 0:
            take(s, load_i64(s, BITS) & 7)
            store_i64(s, HAVE, 0)
            store_i64(s, MODE, M_CHECK)
            return 1
        if need(stream, s, 3) == 0:
            return 0
        store_i64(s, LAST, take(s, 1))
        kind: i64 = take(s, 2)
        if kind == 0:
            take(s, load_i64(s, BITS) & 7)
            store_i64(s, MODE, M_STORED)
        elif kind == 1:
            while index < 288:
                store_i32(s, LENS + index * 4, 8 if index < 144 else (9 if index < 256 else (7 if index < 280 else 8)))
                index += 1
            store_i64(s, LMAX, build(s, LENS, 288, LCOUNT, LSYMBOL, 0))
            index = 0
            while index < 32:
                store_i32(s, LENS + index * 4, 5)
                index += 1
            store_i64(s, DMAXBITS, build(s, LENS, 32, DCOUNT, DSYMBOL, 0))
            store_i64(s, MODE, M_SYMBOL)
        elif kind == 2:
            store_i64(s, MODE, M_TABLE)
        else:
            bad(stream, s, cstr("invalid block type"))
        return 1
    if mode == M_STORED:
        if need(stream, s, 32) == 0:
            return 0
        word: i64 = load_i64(s, HOLD) & 0xFFFFFFFF
        if word & 65535 != (word >> 16) ^ 65535:
            bad(stream, s, cstr("invalid stored block lengths"))
            return 1
        take(s, 32)
        store_i64(s, LENGTH, word & 65535)
        store_i64(s, MODE, M_COPY)
        return 1
    if mode == M_TABLE:
        if need(stream, s, 14) == 0:
            return 0
        store_i64(s, NLEN, take(s, 5) + 257)
        store_i64(s, NDIST, take(s, 5) + 1)
        store_i64(s, NCODE, take(s, 4) + 4)
        store_i64(s, HAVE, 0)
        if load_i64(s, NLEN) > 286 or load_i64(s, NDIST) > 30:
            bad(stream, s, cstr("too many length or distance symbols"))
            return 1
        store_i64(s, MODE, M_LENGTH_CODES)
        return 1
    have: i64 = load_i64(s, HAVE)
    if mode == M_LENGTH_CODES:
        order = global_addr("pcc_zlib_code_order")
        while have < 19:
            index = 0
            if have < load_i64(s, NCODE):
                if need(stream, s, 3) == 0:
                    return 0
                index = take(s, 3)
            store_i32(s, LENS + load_i64(order, have * 8) * 4, index)
            have += 1
            store_i64(s, HAVE, have)
        longest: i64 = build(s, LENS, 19, LCOUNT, LSYMBOL, 1)
        if longest < 0:
            bad(stream, s, cstr("invalid code lengths set"))
            return 1
        store_i64(s, LMAX, longest)
        store_i64(s, HAVE, 0)
        store_i64(s, OFFSET, -1)
        store_i64(s, MODE, M_CODES)
        return 1
    total: i64 = load_i64(s, NLEN) + load_i64(s, NDIST)
    while have < total:
        # A repeat's symbol waits in OFFSET until its extra bits are there.
        symbol: i64 = load_i64(s, OFFSET)
        if symbol < 0:
            symbol = decode(stream, s, 0)
            if symbol == -1:
                return 0
            if symbol < 0:
                bad(stream, s, cstr("invalid bit length repeat"))
                return 1
        if symbol < 16:
            store_i32(s, LENS + have * 4, symbol)
            have += 1
            store_i64(s, HAVE, have)
            continue
        store_i64(s, OFFSET, symbol)
        extra: i64 = 2 if symbol == 16 else (3 if symbol == 17 else 7)
        if need(stream, s, extra) == 0:
            return 0
        value: i64 = 0
        if symbol == 16:
            if have == 0:
                bad(stream, s, cstr("invalid bit length repeat"))
                return 1
            value = load_i32(s, LENS + (have - 1) * 4)
        repeat: i64 = take(s, extra) + (11 if symbol == 18 else 3)
        store_i64(s, OFFSET, -1)
        if have + repeat > total:
            bad(stream, s, cstr("invalid bit length repeat"))
            return 1
        while repeat > 0:
            store_i32(s, LENS + have * 4, value)
            have += 1
            repeat -= 1
        store_i64(s, HAVE, have)
    if load_i32(s, LENS + 1024) == 0:
        bad(stream, s, cstr("invalid code -- missing end-of-block"))
        return 1
    longest = build(s, LENS, load_i64(s, NLEN), LCOUNT, LSYMBOL, 0)
    if longest < 0:
        bad(stream, s, cstr("invalid literal/lengths set"))
        return 1
    store_i64(s, LMAX, longest)
    longest = build(s, LENS + load_i64(s, NLEN) * 4, load_i64(s, NDIST), DCOUNT, DSYMBOL, 0)
    if longest < 0:
        bad(stream, s, cstr("invalid distances set"))
        return 1
    store_i64(s, DMAXBITS, longest)
    store_i64(s, MODE, M_SYMBOL)
    return 1


@c_abi_typed_export("pcc_zlib_inflate_data", "i64", ("ptr", "ptr"))
def block_data(stream: c_ptr, s: c_ptr) -> i64:
    """Write the output of a block. 0 when the input or the room ends."""
    window = ptr_add(s, WINDOW)
    output = load_ptr(stream, NEXT_OUT)
    room: i64 = load_i32(stream, AVAIL_OUT) & 0xFFFFFFFF
    written: i64 = 0
    place: i64 = load_i64(s, WNEXT)
    going: i64 = 1
    while going == 1:
        mode: i64 = load_i64(s, MODE)
        if mode == M_SYMBOL:
            if written == room:
                going = 0
                continue
            symbol: i64 = decode(stream, s, 0)
            if symbol == -1:
                going = 0
            elif symbol >= 0 and symbol < 256:
                store_i8(output, written, symbol)
                store_i8(window, place, symbol)
                written += 1
                place = (place + 1) & 32767
            elif symbol == 256:
                store_i64(s, MODE, M_BLOCK)
                going = 2
            elif symbol < 0 or symbol > 285:
                bad(stream, s, cstr("invalid literal/length code"))
                going = 2
            else:
                store_i64(s, LENGTH, symbol - 257)
                store_i64(s, MODE, M_LENGTH_EXTRA)
        elif mode == M_LENGTH_EXTRA:
            symbol = load_i64(s, LENGTH) * 8
            extra: i64 = load_i64(global_addr("pcc_zlib_length_extra"), symbol)
            if need(stream, s, extra) == 0:
                going = 0
                continue
            store_i64(s, LENGTH, load_i64(global_addr("pcc_zlib_length_base"), symbol) + take(s, extra))
            store_i64(s, MODE, M_DISTANCE)
        elif mode == M_DISTANCE:
            symbol = decode(stream, s, 1)
            if symbol == -1:
                going = 0
            elif symbol < 0 or symbol > 29:
                bad(stream, s, cstr("invalid distance code"))
                going = 2
            else:
                store_i64(s, OFFSET, symbol)
                store_i64(s, MODE, M_DISTANCE_EXTRA)
        elif mode == M_DISTANCE_EXTRA:
            symbol = load_i64(s, OFFSET) * 8
            extra = load_i64(global_addr("pcc_zlib_distance_extra"), symbol)
            if need(stream, s, extra) == 0:
                going = 0
                continue
            distance: i64 = load_i64(global_addr("pcc_zlib_distance_base"), symbol) + take(s, extra)
            have: i64 = load_i64(s, WHAVE) + written
            if distance > have or distance > load_i64(s, DMAX):
                bad(stream, s, cstr("invalid distance too far back"))
                going = 2
                continue
            store_i64(s, OFFSET, distance)
            store_i64(s, MODE, M_MATCH)
        elif mode == M_MATCH:
            count: i64 = load_i64(s, LENGTH)
            back: i64 = (place - load_i64(s, OFFSET)) & 32767
            while count > 0 and written < room:
                value: i64 = load_i8(window, back)
                store_i8(output, written, value)
                store_i8(window, place, value)
                back = (back + 1) & 32767
                place = (place + 1) & 32767
                written += 1
                count -= 1
            store_i64(s, LENGTH, count)
            if count > 0:
                going = 0
            else:
                store_i64(s, MODE, M_SYMBOL)
        else:
            count = load_i64(s, LENGTH)
            while count > 0 and written < room:
                # The held bits are whole bytes here.
                if need(stream, s, 8) == 0:
                    break
                value = take(s, 8)
                store_i8(output, written, value)
                store_i8(window, place, value)
                place = (place + 1) & 32767
                written += 1
                count -= 1
            store_i64(s, LENGTH, count)
            if count > 0:
                going = 0
            else:
                store_i64(s, MODE, M_BLOCK)
                going = 2
    store_i64(s, WNEXT, place)
    have = load_i64(s, WHAVE) + written
    store_i64(s, WHAVE, have if have < 32768 else 32768)
    if written > 0:
        if load_i64(s, WRAP) != 0:
            if load_i64(s, FLAGS) >= 0:
                store_i64(s, CHECK, crc32_update(load_i64(s, CHECK), output, written))
            else:
                store_i64(s, CHECK, adler32_update(load_i64(s, CHECK), output, written))
            store_i64(stream, ADLER, load_i64(s, CHECK))
        store_i64(s, TOTAL, load_i64(s, TOTAL) + written)
        store_i64(stream, TOTAL_OUT, load_i64(stream, TOTAL_OUT) + written)
        store_ptr(stream, NEXT_OUT, ptr_add(output, written))
        store_i32(stream, AVAIL_OUT, room - written)
    return 1 if going == 2 else 0


@c_abi_typed_export("pcc_zlib_inflate_trailer", "i64", ("ptr", "ptr"))
def trailer(stream: c_ptr, s: c_ptr) -> i64:
    if load_i64(s, WRAP) == 0:
        store_i64(s, MODE, M_DONE)
        return 1
    if need(stream, s, 32) == 0:
        return 0
    word: i64 = load_i64(s, HOLD) & 0xFFFFFFFF
    if load_i64(s, MODE) == M_SIZE:
        if word != load_i64(s, TOTAL) & 0xFFFFFFFF:
            bad(stream, s, cstr("incorrect length check"))
            return 1
        take(s, 32)
        store_i64(s, MODE, M_DONE)
        return 1
    if load_i64(s, FLAGS) < 0:
        word = (word & 255) << 24 | (word & 0xFF00) << 8 | (word >> 8) & 0xFF00 | word >> 24
    if word != load_i64(s, CHECK):
        bad(stream, s, cstr("incorrect data check"))
        return 1
    take(s, 32)
    store_i64(s, MODE, M_SIZE if load_i64(s, FLAGS) >= 0 else M_DONE)
    return 1


@c_abi_typed_export("pcc_zlib_inflate", "i32", ("ptr", "i32"))
def inflate(stream: c_ptr, flush: i64) -> i64:
    if ptr_is_null(stream):
        return -2
    s = load_ptr(stream, STATE)
    if ptr_is_null(s) or ptr_is_null(load_ptr(stream, NEXT_OUT)):
        return -2
    before_in: i64 = load_i32(stream, AVAIL_IN) & 0xFFFFFFFF
    before_out: i64 = load_i32(stream, AVAIL_OUT) & 0xFFFFFFFF
    if ptr_is_null(load_ptr(stream, NEXT_IN)) and before_in != 0:
        return -2
    result: i64 = 0
    going: i64 = 1
    while going != 0:
        mode: i64 = load_i64(s, MODE)
        if mode == M_COPY or (mode >= M_SYMBOL and mode <= M_MATCH):
            going = block_data(stream, s)
        elif mode >= M_BLOCK and mode <= M_CODES:
            going = block_start(stream, s)
        elif mode == M_HEAD:
            going = container(stream, s)
        elif mode >= M_GZIP and mode <= M_HEADER_CRC:
            going = gzip_header(stream, s)
        elif mode == M_DICTIONARY_ID:
            going = need(stream, s, 32)
            if going != 0:
                word: i64 = take(s, 32)
                word = (word & 255) << 24 | (word & 0xFF00) << 8 | (word >> 8) & 0xFF00 | word >> 24
                store_i64(s, CHECK, word)
                store_i64(stream, ADLER, word)
                store_i64(s, MODE, M_DICTIONARY)
        elif mode == M_DICTIONARY:
            if load_i64(s, KNOWN) == 0:
                store_i64(stream, TOTAL_IN, load_i64(stream, TOTAL_IN) + before_in - (load_i32(stream, AVAIL_IN) & 0xFFFFFFFF))
                return 2
            store_i64(s, CHECK, 1)
            store_i64(stream, ADLER, 1)
            store_i64(s, MODE, M_BLOCK)
        elif mode == M_CHECK or mode == M_SIZE:
            going = trailer(stream, s)
        elif mode == M_DONE:
            result = 1
            going = 0
        else:
            result = -3
            going = 0
    used: i64 = before_in - (load_i32(stream, AVAIL_IN) & 0xFFFFFFFF)
    store_i64(stream, TOTAL_IN, load_i64(stream, TOTAL_IN) + used)
    if result == 0 and (flush == 4 or (used == 0 and before_out == load_i32(stream, AVAIL_OUT) & 0xFFFFFFFF)):
        return -5
    return result


@c_abi_typed_export("pcc_zlib_inflate_init", "i32", ("ptr", "i32", "ptr", "i32"))
def inflate_init(stream: c_ptr, window_bits: i64, _version: c_ptr, _size: i64) -> i64:
    wrap: i64 = 0
    bits: i64 = window_bits
    if bits < 0:
        if bits < -15:
            return -2
        bits = 0 - bits
    else:
        wrap = (bits >> 4) + 1
        if bits < 48:
            bits = bits & 15
    if wrap > 3 or (bits != 0 and (bits < 8 or bits > 15)):
        return -2
    store_ptr(stream, MSG, null())
    s = calloc(1, STATE_SIZE)
    if ptr_is_null(s):
        return -4
    store_i64(s, WRAP, wrap)
    store_i64(s, WBITS, bits)
    store_i64(s, FLAGS, -1)
    store_i64(s, DMAX, 32768)
    store_ptr(stream, STATE, s)
    store_i64(stream, TOTAL_IN, 0)
    store_i64(stream, TOTAL_OUT, 0)
    return 0


@c_abi_typed_export("pcc_zlib_inflate_end", "i32", ("ptr",))
def inflate_end(stream: c_ptr) -> i64:
    s = load_ptr(stream, STATE)
    if ptr_is_null(s):
        return -2
    free(s)
    store_ptr(stream, STATE, null())
    return 0


@c_abi_typed_export("pcc_zlib_inflate_copy", "i64", ("ptr", "ptr"))
def inflate_copy(target: c_ptr, source: c_ptr) -> i64:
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


@c_abi_typed_export("pcc_zlib_inflate_set_dictionary", "i32", ("ptr", "ptr", "i32"))
def inflate_set_dictionary(stream: c_ptr, data: c_ptr, length: i64) -> i64:
    s = load_ptr(stream, STATE)
    if ptr_is_null(s):
        return -2
    size: i64 = length & 0xFFFFFFFF
    mode: i64 = load_i64(s, MODE)
    if load_i64(s, WRAP) != 0 and mode != M_DICTIONARY:
        return -2
    if mode == M_DICTIONARY and adler32_update(1, data, size) != load_i64(s, CHECK):
        return -3
    window = ptr_add(s, WINDOW)
    index: i64 = size - 32768 if size > 32768 else 0
    place: i64 = load_i64(s, WNEXT)
    have: i64 = load_i64(s, WHAVE) + size
    while index < size:
        store_i8(window, place, load_i8(data, index))
        place = (place + 1) & 32767
        index += 1
    store_i64(s, WNEXT, place)
    store_i64(s, WHAVE, have if have < 32768 else 32768)
    store_i64(s, KNOWN, 1)
    return 0


# For callers that lend their buffers for one call at a time: 64-bit numbers, and between two steps the
# stream, 112 bytes of the caller, holds no address of a buffer.

@c_abi_typed_export("pcc_zlib_inflate_open", "i64", ("ptr", "i64"))
def inflate_open(stream: c_ptr, window_bits: i64) -> i64:
    """Tie memory to a stream that is zero. `pcc_zlib_inflate_close` gives it back."""
    return inflate_init(stream, window_bits, null(), 112)


@c_abi_typed_export("pcc_zlib_inflate_step", "i64", ("ptr", "ptr", "i64", "ptr", "i64", "i64"))
def inflate_step(stream: c_ptr, source: c_ptr, size: i64, out: c_ptr, room: i64, flush: i64) -> i64:
    """Take bytes of `source` and write some to `out`. `pcc_zlib_left` tells how much of both is left."""
    if size < 0 or room < 0 or size > 0x7FFFFFFF or room > 0x7FFFFFFF:
        return -2
    store_ptr(stream, NEXT_IN, source)
    store_i32(stream, AVAIL_IN, size)
    store_ptr(stream, NEXT_OUT, out)
    store_i32(stream, AVAIL_OUT, room)
    result: i64 = inflate(stream, flush)
    store_ptr(stream, NEXT_IN, null())
    store_ptr(stream, NEXT_OUT, null())
    return result


@c_abi_typed_export("pcc_zlib_inflate_close", "i64", ("ptr",))
def inflate_close(stream: c_ptr) -> i64:
    return inflate_end(stream)


@c_abi_typed_export("pcc_zlib_inflate_dictionary", "i64", ("ptr", "ptr", "i64"))
def inflate_dictionary(stream: c_ptr, data: c_ptr, size: i64) -> i64:
    return inflate_set_dictionary(stream, data, size)


@c_abi_typed_export("pcc_zlib_left", "i64", ("ptr", "i64"))
def left(stream: c_ptr, which: i64) -> i64:
    """What the last step left: 0 asks for the bytes that it did not take, 1 for the room that it did not use."""
    if which == 0:
        return load_i32(stream, AVAIL_IN) & 0xFFFFFFFF
    return load_i32(stream, AVAIL_OUT) & 0xFFFFFFFF


@c_abi_typed_export("pcc_zlib_message", "i64", ("ptr", "ptr", "i64"))
def message(stream: c_ptr, out: c_ptr, room: i64) -> i64:
    """Copy the description of the last error. Gives its size in bytes, or 0 if there is none."""
    text = load_ptr(stream, MSG)
    if ptr_is_null(text):
        return 0
    size: i64 = 0
    while size < room and load_i8(text, size) != 0:
        store_i8(out, size, load_i8(text, size))
        size += 1
    return size


@c_abi_typed_export("pcc_zlib_inflate_function", "ptr", ("i64",))
def function_table(number: i64) -> c_ptr:
    """The functions in the order in which zlib.py asks for them."""
    if number == 0:
        return function_addr("pcc_zlib_version")
    if number == 1:
        return function_addr("pcc_zlib_inflate_init")
    if number == 2:
        return function_addr("pcc_zlib_inflate")
    if number == 3:
        return function_addr("pcc_zlib_inflate_end")
    if number == 4:
        return function_addr("pcc_zlib_inflate_copy")
    if number == 5:
        return function_addr("pcc_zlib_inflate_set_dictionary")
    if number == 6:
        return function_addr("pcc_zlib_adler32")
    if number == 7:
        return function_addr("pcc_zlib_crc32")
    return null()
