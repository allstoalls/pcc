"""HPACK, the compression of header fields in HTTP/2 (RFC 7541), one field at a time.

The caller owns all memory. Each direction of a connection has a context of 64
+ 2 * capacity bytes, where the capacity is the largest size that its table of
recent fields may have. In it stand, as 64-bit numbers: the size of the table
by the count of the standard, the size that it may have now, the capacity,
where the records of the table begin and end, how many there are, the smallest
size since the last block and whether a change of size has to be told. A
record holds the sizes of name and value in 4 bytes each, both texts, and its
own size in 4 bytes, so that one can walk from the newest to older ones.
"""
from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_ptr
from pcc.unsafe import (
    cstr, define_global_i64_array, global_addr, load_i8, load_i32, load_i64, memcpy, memmove, memset, ptr_add, store_i8,
    store_i32, store_i64,
)

__pcc_freestanding__ = True

SIZE = 0
LIMIT = 8
CAPACITY = 16
START = 24
END = 32
COUNT = 40
LEAST = 48
CHANGED = 56
TABLE = 64
STATIC: i64 = 61
LARGE: i64 = 1 << 30
BAD: i64 = -1  # The input breaks the rules of the standard.
SHORT: i64 = -2  # The output needs more room. The context is as before.
LOST: i64 = -3  # A block has more fields than fit. The context is right for the next block.

# RFC 7541, appendix A: where the name and the value of each entry stand in `_static_text`, as place and size of 16
# bits each.
define_global_i64_array(
    "pcc_hpack_static",
    42950328320, 844497945034762, 1125985806647306, 281599531089944, 3096353593163800, 1126106065731625,
    1407598222311465, 844699808497721, 844712693399609, 844725578301497, 844738463203385, 844751348105273,
    844764233007161, 844777117909049, 42950590549, 3659664324493411, 42950656127, 42950525070, 42950066331,
    42951442593, 42949869756, 42950000831, 42950525124, 42950525137, 42950918366, 42950721777, 42950721793,
    42950590737, 42950721823, 42950525231, 42950459708, 42950066504, 42949935438, 42949935442, 42950066518,
    42950132060, 42949935459, 42949935463, 42950197611, 42950787443, 42950525316, 42950197649, 42950918553,
    42950525356, 42949935545, 42950197693, 42950459845, 42950853073, 42950918627, 42950001142, 42950132219,
    42950132226, 42950394377, 42950066708, 42950328858, 42951311908, 42950787645, 42950328910, 42949935704,
    42949870172, 42950722143,
)

# RFC 7541, appendix B: the code of each byte and of the end, below its length at bit 32. The codes of one length
# follow each other in the order of their bytes, so that the first of each length, how many there are (bit 32) and
# their place among all (bit 48) are enough to read them.
define_global_i64_array(
    "pcc_hpack_codes",
    55834583032, 98792636376, 120527519714, 120527519715, 120527519716, 120527519717, 120527519718, 120527519719,
    120527519720, 103095992298, 129922760700, 120527519721, 120527519722, 129922760701, 120527519723, 120527519724,
    120527519725, 120527519726, 120527519727, 120527519728, 120527519729, 120527519730, 129922760702, 120527519731,
    120527519732, 120527519733, 120527519734, 120527519735, 120527519736, 120527519737, 120527519738, 120527519739,
    25769803796, 42949673976, 42949673977, 51539611642, 55834583033, 25769803797, 34359738616, 47244642298,
    42949673978, 42949673979, 34359738617, 47244642299, 34359738618, 25769803798, 25769803799, 25769803800,
    21474836480, 21474836481, 21474836482, 25769803801, 25769803802, 25769803803, 25769803804, 25769803805,
    25769803806, 25769803807, 30064771164, 34359738619, 64424542204, 25769803808, 51539611643, 42949673980,
    55834583034, 25769803809, 30064771165, 30064771166, 30064771167, 30064771168, 30064771169, 30064771170,
    30064771171, 30064771172, 30064771173, 30064771174, 30064771175, 30064771176, 30064771177, 30064771178,
    30064771179, 30064771180, 30064771181, 30064771182, 30064771183, 30064771184, 30064771185, 30064771186,
    34359738620, 30064771187, 34359738621, 55834583035, 81604902896, 55834583036, 60129558524, 25769803810,
    64424542205, 21474836483, 25769803811, 21474836484, 25769803812, 21474836485, 25769803813, 25769803814,
    25769803815, 21474836486, 30064771188, 30064771189, 25769803816, 25769803817, 25769803818, 21474836487,
    25769803819, 30064771190, 25769803820, 21474836488, 21474836489, 25769803821, 30064771191, 30064771192,
    30064771193, 30064771194, 30064771195, 64424542206, 47244642300, 60129558525, 55834583037, 120527519740,
    85900394470, 94493474770, 85900394471, 85900394472, 94493474771, 94493474772, 94493474773, 98792636377,
    94493474774, 98792636378, 98792636379, 98792636380, 98792636381, 98792636382, 103095992299, 98792636383,
    103095992300, 103095992301, 94493474775, 98792636384, 103095992302, 98792636385, 98792636386, 98792636387,
    98792636388, 90196410332, 94493474776, 98792636389, 94493474777, 98792636390, 98792636391, 103095992303,
    94493474778, 90196410333, 85900394473, 94493474779, 94493474780, 98792636392, 98792636393, 90196410334,
    98792636394, 94493474781, 94493474782, 103095992304, 90196410335, 94493474783, 98792636395, 98792636396,
    90196410336, 90196410337, 94493474784, 90196410338, 98792636397, 94493474785, 98792636398, 98792636399,
    85900394474, 94493474786, 94493474787, 94493474788, 98792636400, 94493474789, 94493474790, 98792636401,
    111736258528, 111736258529, 85900394475, 81604902897, 94493474791, 98792636402, 94493474792, 107407736812,
    111736258530, 111736258531, 111736258532, 116098334686, 116098334687, 111736258533, 103095992305, 107407736813,
    81604902898, 90196410339, 111736258534, 116098334688, 116098334689, 111736258535, 116098334690, 103095992306,
    90196410340, 90196410341, 111736258536, 111736258537, 120527519741, 116098334691, 116098334692, 116098334693,
    85900394476, 103095992307, 85900394477, 90196410342, 94493474793, 90196410343, 90196410344, 98792636403,
    94493474794, 94493474795, 107407736814, 107407736815, 103095992308, 103095992309, 111736258538, 98792636404,
    111736258539, 116098334694, 111736258540, 111736258541, 116098334695, 116098334696, 116098334697, 116098334698,
    116098334699, 120527519742, 116098334700, 116098334701, 116098334702, 116098334703, 116098334704, 111736258542,
    129922760703,
)
define_global_i64_array(
    "pcc_hpack_lengths",
    0, 0, 0, 0, 0, 42949672960, 2814861436256276, 10133236600537180, 19140324186128632, 0, 20829169751426040,
    22236536045045754, 23080956680212474, 23643923813507064, 25332756493910012, 25895710742315004, 0, 0, 0,
    26740135672938480, 27584582078431206, 29836403368001500, 33495633901912018, 40813996185485272, 48976697504038890,
    52354362881605612, 53480310066642912, 57702451964280798, 63050519605673954, 0, 71213187361406972,
)
define_global_i64_array(
    "pcc_hpack_symbols",
    48, 49, 50, 97, 99, 101, 105, 111, 115, 116, 32, 37, 45, 46, 47, 51, 52, 53, 54, 55, 56, 57, 61, 65, 95, 98, 100,
    102, 103, 104, 108, 109, 110, 112, 114, 117, 58, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81,
    82, 83, 84, 85, 86, 87, 89, 106, 107, 113, 118, 119, 120, 121, 122, 38, 42, 44, 59, 88, 90, 33, 34, 40, 41, 63,
    39, 43, 124, 35, 62, 0, 36, 64, 91, 93, 126, 94, 125, 60, 96, 123, 92, 195, 208, 128, 130, 131, 162, 184, 194,
    224, 226, 153, 161, 167, 172, 176, 177, 179, 209, 216, 217, 227, 229, 230, 129, 132, 133, 134, 136, 146, 154, 156,
    160, 163, 164, 169, 170, 173, 178, 181, 185, 186, 187, 189, 190, 196, 198, 228, 232, 233, 1, 135, 137, 138, 139,
    140, 141, 143, 147, 149, 150, 151, 152, 155, 157, 158, 165, 166, 168, 174, 175, 180, 182, 183, 188, 191, 197, 231,
    239, 9, 142, 144, 145, 148, 159, 171, 206, 215, 225, 236, 237, 199, 207, 234, 235, 192, 193, 200, 201, 202, 205,
    210, 213, 218, 219, 238, 240, 242, 243, 255, 203, 204, 211, 212, 214, 221, 222, 223, 241, 244, 245, 246, 247, 248,
    250, 251, 252, 253, 254, 2, 3, 4, 5, 6, 7, 8, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 23, 24, 25, 26, 27, 28, 29,
    30, 31, 127, 220, 249, 10, 13, 22, 256,
)

@c_abi_export("pcc_hpack_static_text")
def _static_text() -> c_ptr:
    return cstr(
        ":authority:methodGETPOST:path//index.html:schemehttphttps:status200204206304400404500accept-charsetaccep"
        "t-encodinggzip, deflateaccept-languageaccept-rangesacceptaccess-control-allow-originageallowauthorizatio"
        "ncache-controlcontent-dispositioncontent-encodingcontent-languagecontent-lengthcontent-locationcontent-r"
        "angecontent-typecookiedateetagexpectexpiresfromhostif-matchif-modified-sinceif-none-matchif-rangeif-unmo"
        "dified-sincelast-modifiedlinklocationmax-forwardsproxy-authenticateproxy-authorizationrangerefererrefres"
        "hretry-afterserverset-cookiestrict-transport-securitytransfer-encodinguser-agentvaryviawww-authenticate"
    )


@c_abi_export("pcc_hpack_same")
def _same(a: c_ptr, b: c_ptr, size: i64) -> i64:
    i: i64 = 0
    while i < size:
        if load_i8(a, i) != load_i8(b, i):
            return 0
        i += 1
    return 1


@c_abi_typed_export("pcc_hpack_init", "i64", ("ptr", "i64", "i64"))
def init(context: c_ptr, size: i64, capacity: i64) -> i64:
    """Make the context for a table of at most `capacity` bytes. Gives 0, or SHORT for too little memory."""
    if capacity < 0 or size < TABLE + 2 * capacity:
        return SHORT
    memset(context, 0, TABLE)
    store_i64(context, LIMIT, capacity)
    store_i64(context, CAPACITY, capacity)
    store_i64(context, LEAST, capacity)
    return 0


@c_abi_export("pcc_hpack_evict")
def _evict(c: c_ptr, room: i64) -> i64:
    """Drop the oldest fields until so many bytes of the table are in use at most."""
    size: i64 = load_i64(c, SIZE)
    start: i64 = load_i64(c, START)
    count: i64 = load_i64(c, COUNT)
    while size > room and count > 0:
        record = ptr_add(c, TABLE + start)
        texts: i64 = load_i32(record, 0) + load_i32(record, 4)
        size -= texts + 32
        start += texts + 12
        count -= 1
    if count == 0:
        start = 0
        store_i64(c, END, 0)
    store_i64(c, SIZE, size)
    store_i64(c, START, start)
    store_i64(c, COUNT, count)
    return 0


@c_abi_export("pcc_hpack_add")
def _add(c: c_ptr, name: c_ptr, name_size: i64, value: c_ptr, value_size: i64) -> i64:
    """Remember a field. One that is larger than the whole table leaves it empty."""
    size: i64 = name_size + value_size + 32
    limit: i64 = load_i64(c, LIMIT)
    _evict(c, limit - size if size < limit else 0)
    if size > limit:
        return 0
    start: i64 = load_i64(c, START)
    end: i64 = load_i64(c, END)
    table = ptr_add(c, TABLE)
    if end + size > 2 * load_i64(c, CAPACITY):
        memmove(table, ptr_add(table, start), end - start)
        end -= start
        store_i64(c, START, 0)
    record = ptr_add(table, end)
    store_i32(record, 0, name_size)
    store_i32(record, 4, value_size)
    memcpy(ptr_add(record, 8), name, name_size)
    memcpy(ptr_add(record, 8 + name_size), value, value_size)
    store_i32(record, size - 24, size - 20)
    store_i64(c, END, end + size - 20)
    store_i64(c, SIZE, load_i64(c, SIZE) + size)
    store_i64(c, COUNT, load_i64(c, COUNT) + 1)
    return 0


@c_abi_export("pcc_hpack_record")
def _record(c: c_ptr, back: i64) -> c_ptr:
    """The record of a recent field, 0 for the newest."""
    at = ptr_add(c, TABLE + load_i64(c, END))
    while back >= 0:
        at = ptr_add(at, 0 - load_i32(at, -4))
        back -= 1
    return at


@c_abi_typed_export("pcc_hpack_resize", "i64", ("ptr", "i64"))
def resize(context: c_ptr, size: i64) -> i64:
    """For a writer: the other side allows a table of this size. The next field tells the size that is used."""
    limit: i64 = load_i64(context, CAPACITY)
    if size < limit:
        limit = size
    if limit == load_i64(context, LIMIT):
        return 0
    if limit < load_i64(context, LEAST):
        store_i64(context, LEAST, limit)
    store_i64(context, LIMIT, limit)
    store_i64(context, CHANGED, 1)
    _evict(context, limit)
    return 0


# Reading ---------------------------------------------------------------

@c_abi_export("pcc_hpack_read_number")
def _read_number(data: c_ptr, size: i64, at: i64, bits: i64) -> i64:
    """RFC 7541, 5.1. Gives the next place << 32 | number, or BAD."""
    if at >= size:
        return BAD
    most: i64 = (1 << bits) - 1
    value: i64 = load_i8(data, at) & most
    at += 1
    if value < most:
        return at << 32 | value
    shift: i64 = 0
    while at < size and shift < 35:
        byte: i64 = load_i8(data, at) & 255
        value += (byte & 127) << shift
        if value >= LARGE:
            return BAD
        at += 1
        if byte < 128:
            return at << 32 | value
        shift += 7
    return BAD


@c_abi_typed_export("pcc_hpack_huffman_decode", "i64", ("ptr", "i64", "ptr", "i64"))
def huffman_decode(data: c_ptr, size: i64, out: c_ptr, room: i64) -> i64:
    """Write the bytes of a text in the code of appendix B and give their number, or BAD or SHORT."""
    lengths = global_addr("pcc_hpack_lengths")
    symbols = global_addr("pcc_hpack_symbols")
    hold: i64 = 0
    bits: i64 = 0
    at: i64 = 0
    written: i64 = 0
    while True:
        while bits < 32 and at < size:
            hold = (hold << 8 | load_i8(data, at) & 255) & 0xFFFFFFFFFF
            bits += 8
            at += 1
        length: i64 = 5
        symbol: i64 = -1
        while length <= bits and length <= 30:
            row: i64 = load_i64(lengths, length * 8)
            place: i64 = (hold >> bits - length & (1 << length) - 1) - (row & 0xFFFFFFFF)
            if place >= 0 and place < (row >> 32 & 0xFFFF):
                symbol = load_i64(symbols, (place + (row >> 48)) * 8)
                break
            length += 1
        if symbol < 0:
            # What is left fills the last byte with ones.
            if bits > 7 or hold & (1 << bits) - 1 != (1 << bits) - 1:
                return BAD
            return written
        if symbol == 256:
            return BAD
        if written >= room:
            return SHORT
        store_i8(out, written, symbol)
        written += 1
        bits -= length


@c_abi_export("pcc_hpack_read_text")
def _read_text(data: c_ptr, size: i64, at: i64, out: c_ptr, room: i64) -> i64:
    """RFC 7541, 5.2. Gives the next place << 32 | the size of the text in `out`, or an error."""
    if at >= size:
        return BAD
    packed: i64 = load_i8(data, at) & 128
    number: i64 = _read_number(data, size, at, 7)
    if number < 0:
        return BAD
    length: i64 = number & 0xFFFFFFFF
    at = number >> 32
    if length > size - at:
        return BAD
    if packed == 0:
        if length > room:
            return SHORT
        memcpy(out, ptr_add(data, at), length)
        return at + length << 32 | length
    written: i64 = huffman_decode(ptr_add(data, at), length, out, room)
    if written < 0:
        return written
    return at + length << 32 | written


@c_abi_export("pcc_hpack_copy")
def _copy(c: c_ptr, index: i64, out: c_ptr, room: i64, whole: i64) -> i64:
    """Write the name of an entry of both tables, and if `whole` its value. Gives both sizes as `_read_text` does."""
    source = _static_text()
    name_size: i64 = 0
    value_size: i64 = 0
    value_at: i64 = 0
    if index < 1:
        return BAD
    if index <= STATIC:
        entry: i64 = load_i64(global_addr("pcc_hpack_static"), index * 8 - 8)
        name_size = entry >> 16 & 0xFFFF
        value_at = (entry >> 32 & 0xFFFF) - (entry & 0xFFFF)
        value_size = entry >> 48
        source = ptr_add(source, entry & 0xFFFF)
    else:
        if index - STATIC > load_i64(c, COUNT):
            return BAD
        source = _record(c, index - STATIC - 1)
        name_size = load_i32(source, 0)
        value_size = load_i32(source, 4)
        value_at = name_size
        source = ptr_add(source, 8)
    if whole == 0:
        value_size = 0
    if name_size + value_size > room:
        return SHORT
    memcpy(out, source, name_size)
    memcpy(ptr_add(out, name_size), ptr_add(source, value_at), value_size)
    return name_size << 32 | value_size


@c_abi_export("pcc_hpack_field")
def _field(context: c_ptr, block: c_ptr, size: i64, at: i64, out: c_ptr, texts: c_ptr, room: i64) -> i64:
    """Read one field: three numbers to `out`, name and value to `texts`."""
    began: i64 = at
    sizes: i64 = 0
    first: i64 = 0
    number: i64 = 0
    while True:
        if at == size:
            store_i32(out, 0, 0)
            store_i32(out, 4, 0)
            store_i32(out, 8, 2)
            return size
        first = load_i8(block, at) & 255
        if first & 224 != 32:
            break
        number = _read_number(block, size, at, 5)
        if began != 0 or number < 0 or (number & 0xFFFFFFFF) > load_i64(context, CAPACITY):
            return BAD
        store_i64(context, LIMIT, number & 0xFFFFFFFF)
        _evict(context, number & 0xFFFFFFFF)
        at = number >> 32
    if first >= 128:
        number = _read_number(block, size, at, 7)
        if number < 0:
            return BAD
        sizes = _copy(context, number & 0xFFFFFFFF, texts, room, 1)
        if sizes < 0:
            return sizes
        store_i32(out, 0, sizes >> 32)
        store_i32(out, 4, sizes & 0xFFFFFFFF)
        store_i32(out, 8, 0)
        return number >> 32
    number = _read_number(block, size, at, 6 if first >= 64 else 4)
    if number < 0:
        return BAD
    at = number >> 32
    name_size: i64 = 0
    if number & 0xFFFFFFFF == 0:
        sizes = _read_text(block, size, at, texts, room)
        if sizes < 0:
            return sizes
        at = sizes >> 32
        name_size = sizes & 0xFFFFFFFF
    else:
        sizes = _copy(context, number & 0xFFFFFFFF, texts, room, 0)
        if sizes < 0:
            return sizes
        name_size = sizes >> 32
    sizes = _read_text(block, size, at, ptr_add(texts, name_size), room - name_size)
    if sizes < 0:
        return sizes
    if first >= 64:
        _add(context, texts, name_size, ptr_add(texts, name_size), sizes & 0xFFFFFFFF)
    store_i32(out, 0, name_size)
    store_i32(out, 4, sizes & 0xFFFFFFFF)
    store_i32(out, 8, 1 if first & 240 == 16 else 0)
    return sizes >> 32


@c_abi_typed_export("pcc_hpack_decode", "i64", ("ptr", "ptr", "i64", "i64", "ptr", "i64"))
def decode(context: c_ptr, block: c_ptr, size: i64, at: i64, out: c_ptr, room: i64) -> i64:
    """Read the field of a header block that starts at `at`, and give where the next one starts, or BAD or SHORT.

    `out` gets three numbers of 4 bytes, the lowest first, and then the name and the value: the size of the name, that
    of the value, and 1 for a field that must never be put into a table, 2 if the block ends without a field, else 0.
    """
    if room < 12:
        return SHORT
    if at < 0 or at > size:
        return BAD
    return _field(context, block, size, at, out, ptr_add(out, 12), room - 12)


@c_abi_typed_export("pcc_hpack_decode_block", "i64", ("ptr", "ptr", "i64", "ptr", "i64", "ptr", "i64"))
def decode_block(context: c_ptr, block: c_ptr, size: i64, texts: c_ptr, room: i64, sizes: c_ptr, sizes_room: i64) -> i64:
    """Read a whole header block: names and values one after the other, and for each field three numbers of 4 bytes as
    `pcc_hpack_decode` gives them. Gives how many fields there are, or BAD, LOST, or SHORT for a single field that is
    larger than `texts`. After BAD and SHORT the context cannot be used any more.
    """
    most: i64 = sizes_room // 12
    at: i64 = 0
    used: i64 = 0
    count: i64 = 0
    lost: i64 = 0
    if most < 1:
        return SHORT
    while at < size:
        if count == most:
            lost = 1
            count = 0
            used = 0
        head = ptr_add(sizes, count * 12)
        after: i64 = _field(context, block, size, at, head, ptr_add(texts, used), room - used)
        if after == SHORT and used > 0:
            lost = 1
            count = 0
            used = 0
            continue
        if after < 0:
            return after
        at = after
        if load_i32(head, 8) != 2:
            used += load_i32(head, 0) + load_i32(head, 4)
            count += 1
    return LOST if lost != 0 else count


# Writing ---------------------------------------------------------------

@c_abi_export("pcc_hpack_write_number")
def _write_number(out: c_ptr, at: i64, first: i64, bits: i64, value: i64) -> i64:
    """Write a number behind the bits `first`. Gives the next place."""
    most: i64 = (1 << bits) - 1
    if value < most:
        store_i8(out, at, first | value)
        return at + 1
    store_i8(out, at, first | most)
    at += 1
    value -= most
    while value > 127:
        store_i8(out, at, value & 127 | 128)
        value = value >> 7
        at += 1
    store_i8(out, at, value)
    return at + 1


@c_abi_typed_export("pcc_hpack_huffman_size", "i64", ("ptr", "i64"))
def huffman_size(data: c_ptr, size: i64) -> i64:
    """How many bytes `pcc_hpack_huffman_encode` writes."""
    codes = global_addr("pcc_hpack_codes")
    bits: i64 = 0
    i: i64 = 0
    while i < size:
        bits += load_i64(codes, (load_i8(data, i) & 255) * 8) >> 32
        i += 1
    return bits + 7 >> 3


@c_abi_typed_export("pcc_hpack_huffman_encode", "i64", ("ptr", "i64", "ptr", "i64"))
def huffman_encode(data: c_ptr, size: i64, out: c_ptr, room: i64) -> i64:
    """Write a text in the code of appendix B. Gives the number of bytes, or SHORT."""
    if huffman_size(data, size) > room:
        return SHORT
    codes = global_addr("pcc_hpack_codes")
    hold: i64 = 0
    bits: i64 = 0
    at: i64 = 0
    i: i64 = 0
    while i < size:
        code: i64 = load_i64(codes, (load_i8(data, i) & 255) * 8)
        hold = (hold & 255) << (code >> 32) | code & 0xFFFFFFFF
        bits += code >> 32
        while bits >= 8:
            bits -= 8
            store_i8(out, at, hold >> bits & 255)
            at += 1
        i += 1
    if bits > 0:
        store_i8(out, at, (hold << 8 - bits | (1 << 8 - bits) - 1) & 255)
        at += 1
    return at


@c_abi_export("pcc_hpack_write_text")
def _write_text(out: c_ptr, at: i64, data: c_ptr, size: i64) -> i64:
    packed: i64 = huffman_size(data, size)
    if packed < size:
        at = _write_number(out, at, 128, 7, packed)
        huffman_encode(data, size, ptr_add(out, at), packed)
        return at + packed
    at = _write_number(out, at, 0, 7, size)
    memcpy(ptr_add(out, at), data, size)
    return at + size


@c_abi_export("pcc_hpack_find")
def _find(c: c_ptr, name: c_ptr, name_size: i64, value: c_ptr, value_size: i64) -> i64:
    """The index of a field, or the negative one of an entry with the same name, or 0."""
    found: i64 = 0
    i: i64 = 1
    table = global_addr("pcc_hpack_static")
    texts = _static_text()
    while i <= STATIC:
        entry: i64 = load_i64(table, i * 8 - 8)
        if entry >> 16 & 0xFFFF == name_size and _same(ptr_add(texts, entry & 0xFFFF), name, name_size) != 0:
            if entry >> 48 == value_size and _same(ptr_add(texts, entry >> 32 & 0xFFFF), value, value_size) != 0:
                return i
            if found == 0:
                found = 0 - i
        i += 1
    at = ptr_add(c, TABLE + load_i64(c, END))
    count: i64 = load_i64(c, COUNT)
    i = 0
    while i < count:
        at = ptr_add(at, 0 - load_i32(at, -4))
        if load_i32(at, 0) == name_size and _same(ptr_add(at, 8), name, name_size) != 0:
            if load_i32(at, 4) == value_size and _same(ptr_add(at, 8 + name_size), value, value_size) != 0:
                return STATIC + 1 + i
            if found == 0:
                found = 0 - STATIC - 1 - i
        i += 1
    return found


@c_abi_typed_export("pcc_hpack_encode", "i64", ("ptr", "ptr", "i64", "ptr", "i64", "i64", "ptr", "i64"))
def encode(context: c_ptr, name: c_ptr, name_size: i64, value: c_ptr, value_size: i64, secret: i64, out: c_ptr,
           room: i64) -> i64:
    """Write one field of a header block. A `secret` one is kept out of all tables. Gives the bytes, or SHORT.

    There must be room for both texts and 40 bytes.
    """
    if name_size < 0 or value_size < 0 or room < name_size + value_size + 40:
        return SHORT
    at: i64 = 0
    limit: i64 = load_i64(context, LIMIT)
    if load_i64(context, CHANGED) != 0:
        if load_i64(context, LEAST) < limit:
            at = _write_number(out, at, 32, 5, load_i64(context, LEAST))
        at = _write_number(out, at, 32, 5, limit)
        store_i64(context, CHANGED, 0)
        store_i64(context, LEAST, limit)
    index: i64 = _find(context, name, name_size, value, value_size)
    if index > 0 and secret == 0:
        return _write_number(out, at, 128, 7, index)
    if index < 0:
        index = 0 - index
    # These differ from message to message, so they would only push others out: :path, age, content-length, etag,
    # if-modified-since, if-none-match, location and set-cookie.
    kept: i64 = 1
    if index == 4 or index == 21 or index == 28 or index == 34 or index == 40 or index == 41 or index == 46 or index == 55:
        kept = 0
    if (name_size + value_size + 32) * 4 > limit * 3:
        kept = 0
    if secret != 0:
        at = _write_number(out, at, 16, 4, index)
    elif kept != 0:
        at = _write_number(out, at, 64, 6, index)
    else:
        at = _write_number(out, at, 0, 4, index)
    if index == 0:
        at = _write_text(out, at, name, name_size)
    at = _write_text(out, at, value, value_size)
    if secret == 0 and kept != 0:
        _add(context, name, name_size, value, value_size)
    return at


@c_abi_typed_export("pcc_hpack_encode_block", "i64", ("ptr", "ptr", "i64", "ptr", "i64", "ptr", "i64"))
def encode_block(context: c_ptr, texts: c_ptr, size: i64, sizes: c_ptr, sizes_size: i64, out: c_ptr, room: i64) -> i64:
    """Write a whole header block. Names and values stand one after the other in `texts`, and `sizes` has three numbers
    of 4 bytes for each field: both sizes, and 1 for a secret one. Gives the bytes, BAD for sizes that go beyond the
    texts, or SHORT if there is no room for the texts and 40 bytes for each field. The context is as before then.
    """
    count: i64 = sizes_size // 12
    used: i64 = 0
    i: i64 = 0
    while i < count:
        name_size: i64 = load_i32(sizes, i * 12)
        value_size: i64 = load_i32(sizes, i * 12 + 4)
        if name_size < 0 or value_size < 0 or name_size + value_size > size - used:
            return BAD
        used += name_size + value_size
        i += 1
    if room < used + count * 40:
        return SHORT
    at: i64 = 0
    used = 0
    i = 0
    while i < count:
        name_size = load_i32(sizes, i * 12)
        value_size = load_i32(sizes, i * 12 + 4)
        at += encode(context, ptr_add(texts, used), name_size, ptr_add(texts, used + name_size), value_size,
                     load_i32(sizes, i * 12 + 8), ptr_add(out, at), room - at)
        used += name_size + value_size
        i += 1
    return at
