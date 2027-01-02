"""MD5, SHA-1, SHA-2 and HMAC of bytes that arrive in parts.

Any source language can use them: the caller owns the memory of a context and
of the result. A context of CONTEXT bytes holds the state words, at 64 the
number of bytes so far, at 72 how many of them wait for a whole block, at 80
that block and at 208 the kind. A context of HMAC is two of them, for the
inner and the outer hash.

kind   function   bytes of the result
1      MD5        16
2      SHA-1      20
3      SHA-224    28
4      SHA-256    32
5      SHA-384    48
6      SHA-512    64
"""
from pcc import i64
from pcc.extern import c_abi_export, c_abi_typed_export, c_ptr
from pcc.unsafe import (
    define_global_i32_array, define_global_i64_array, global_addr, load_i8, load_i32, load_i64, logical_shift_left_i64,
    logical_shift_right_i64, memcpy, memset, ptr_add, sha256_compress_block, stack_alloc, store_i8, store_i32, store_i64,
)

__pcc_freestanding__ = True

CONTEXT: i64 = 216

# FIPS 180-4, 5.3: the first words of SHA-1 (and, with four, of MD5), SHA-224 and SHA-256.
define_global_i32_array(
    "pcc_digest_words_32",
    0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0, 0x0, 0x0, 0x0,
    0xC1059ED8, 0x367CD507, 0x3070DD17, 0xF70E5939, 0xFFC00B31, 0x68581511, 0x64F98FA7, 0xBEFA4FA4,
    0x6A09E667, 0xBB67AE85, 0x3C6EF372, 0xA54FF53A, 0x510E527F, 0x9B05688C, 0x1F83D9AB, 0x5BE0CD19,
)
define_global_i64_array(
    "pcc_digest_words_64",
    -0x344462A23EFA6128, 0x629A292A367CD507, -0x6EA6FEA5CF8F22E9, 0x152FECD8F70E5939,
    0x67332667FFC00B31, -0x714BB57897A7EAEF, -0x24F3D1F29B067059, 0x47B5481DBEFA4FA4,
    0x6A09E667F3BCC908, -0x4498517A7B3558C5, 0x3C6EF372FE94F82B, -0x5AB00AC5A0E2C90F,
    0x510E527FADE682D1, -0x64FA9773D4C193E1, 0x1F83D9ABFB41BD6B, 0x5BE0CD19137E2179,
)

define_global_i32_array(
    "pcc_sha256_round_constants",
    0x428A2F98, 0x71374491, 0xB5C0FBCF, 0xE9B5DBA5,
    0x3956C25B, 0x59F111F1, 0x923F82A4, 0xAB1C5ED5,
    0xD807AA98, 0x12835B01, 0x243185BE, 0x550C7DC3,
    0x72BE5D74, 0x80DEB1FE, 0x9BDC06A7, 0xC19BF174,
    0xE49B69C1, 0xEFBE4786, 0x0FC19DC6, 0x240CA1CC,
    0x2DE92C6F, 0x4A7484AA, 0x5CB0A9DC, 0x76F988DA,
    0x983E5152, 0xA831C66D, 0xB00327C8, 0xBF597FC7,
    0xC6E00BF3, 0xD5A79147, 0x06CA6351, 0x14292967,
    0x27B70A85, 0x2E1B2138, 0x4D2C6DFC, 0x53380D13,
    0x650A7354, 0x766A0ABB, 0x81C2C92E, 0x92722C85,
    0xA2BFE8A1, 0xA81A664B, 0xC24B8B70, 0xC76C51A3,
    0xD192E819, 0xD6990624, 0xF40E3585, 0x106AA070,
    0x19A4C116, 0x1E376C08, 0x2748774C, 0x34B0BCB5,
    0x391C0CB3, 0x4ED8AA4A, 0x5B9CCA4F, 0x682E6FF3,
    0x748F82EE, 0x78A5636F, 0x84C87814, 0x8CC70208,
    0x90BEFFFA, 0xA4506CEB, 0xBEF9A3F7, 0xC67178F2,
)

# FIPS 180-4: the first 64 bits of the fractional parts of the cube roots of
# the first 80 primes.
define_global_i64_array(
    "pcc_sha512_round_constants",
    0x428a2f98d728ae22, 0x7137449123ef65cd, -0x4a3f043013b2c4d1,
    -0x164a245a7e762444, 0x3956c25bf348b538, 0x59f111f1b605d019,
    -0x6dc07d5b50e6b065, -0x54e3a12a25927ee8, -0x27f855675cfcfdbe,
    0x12835b0145706fbe, 0x243185be4ee4b28c, 0x550c7dc3d5ffb4e2,
    0x72be5d74f27b896f, -0x7f214e01c4e9694f, -0x6423f958da38edcb,
    -0x3e640e8b3096d96c, -0x1b64963e610eb52e, -0x1041b879c7b0da1d,
    0xfc19dc68b8cd5b5, 0x240ca1cc77ac9c65, 0x2de92c6f592b0275,
    0x4a7484aa6ea6e483, 0x5cb0a9dcbd41fbd4, 0x76f988da831153b5,
    -0x67c1aead11992055, -0x57ce3992d24bcdf0, -0x4ffcd8376704dec1,
    -0x40a680384110f11c, -0x391ff40cc257703e, -0x2a586eb86cf558db,
    0x6ca6351e003826f, 0x142929670a0e6e70, 0x27b70a8546d22ffc,
    0x2e1b21385c26c926, 0x4d2c6dfc5ac42aed, 0x53380d139d95b3df,
    0x650a73548baf63de, 0x766a0abb3c77b2a8, -0x7e3d36d1b812511a,
    -0x6d8dd37aeb7dcac5, -0x5d40175eb30efc9c, -0x57e599b443bdcfff,
    -0x3db4748f2f07686f, -0x3893ae5cf9ab41d0, -0x2e6d17e62910ade8,
    -0x2966f9dbaa9a56f0, -0xbf1ca7aa88edfd6, 0x106aa07032bbd1b8,
    0x19a4c116b8d2d0c8, 0x1e376c085141ab53, 0x2748774cdf8eeb99,
    0x34b0bcb5e19b48a8, 0x391c0cb3c5c95a63, 0x4ed8aa4ae3418acb,
    0x5b9cca4f7763e373, 0x682e6ff3d6b2b8a3, 0x748f82ee5defb2fc,
    0x78a5636f43172f60, -0x7b3787eb5e0f548e, -0x7338fdf7e59bc614,
    -0x6f410005dc9ce1d8, -0x5baf9314217d4217, -0x41065c084d3986eb,
    -0x398e870d1c8dacd5, -0x35d8c13115d99e64, -0x2e794738de3f3df9,
    -0x15258229321f14e2, -0xa82b08011912e88, 0x6f067aa72176fba,
    0xa637dc5a2c898a6, 0x113f9804bef90dae, 0x1b710b35131c471b,
    0x28db77f523047d84, 0x32caab7b40c72493, 0x3c9ebe0a15c9bebc,
    0x431d67c49c100d4c, 0x4cc5d4becb3e42b6, 0x597f299cfc657e2a,
    0x5fcb6fab3ad6faec, 0x6c44198c4a475817,
)

define_global_i64_array(
    "pcc_md5_round_constants",
    0xd76aa478, 0xe8c7b756, 0x242070db, 0xc1bdceee,
    0xf57c0faf, 0x4787c62a, 0xa8304613, 0xfd469501,
    0x698098d8, 0x8b44f7af, 0xffff5bb1, 0x895cd7be,
    0x6b901122, 0xfd987193, 0xa679438e, 0x49b40821,
    0xf61e2562, 0xc040b340, 0x265e5a51, 0xe9b6c7aa, 0xd62f105d,
    0x02441453, 0xd8a1e681, 0xe7d3fbc8, 0x21e1cde6,
    0xc33707d6, 0xf4d50d87, 0x455a14ed, 0xa9e3e905,
    0xfcefa3f8, 0x676f02d9, 0x8d2a4c8a, 0xfffa3942,
    0x8771f681, 0x6d9d6122, 0xfde5380c, 0xa4beea44,
    0x4bdecfa9, 0xf6bb4b60, 0xbebfbc70, 0x289b7ec6,
    0xeaa127fa, 0xd4ef3085, 0x04881d05, 0xd9d4d039,
    0xe6db99e5, 0x1fa27cf8, 0xc4ac5665, 0xf4292244,
    0x432aff97, 0xab9423a7, 0xfc93a039, 0x655b59c3,
    0x8f0ccc92, 0xffeff47d, 0x85845dd1, 0x6fa87e4f,
    0xfe2ce6e0, 0xa3014314, 0x4e0811a1, 0xf7537e82,
    0xbd3af235, 0x2ad7d2bb, 0xeb86d391,
)


define_global_i64_array(
    "pcc_md5_rotate_counts",
    7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22,
    5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20, 5, 9, 14, 20,
    4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23,
    6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21,
)


@c_abi_export("pcc_rotate_right_32")
def _rotr32(value: i64, count: i64) -> i64:
    value = value & 0xFFFFFFFF
    return logical_shift_right_i64(value, count) | (logical_shift_left_i64(value, 32 - count) & 0xFFFFFFFF)


@c_abi_export("pcc_rotate_right_64")
def _rotr64(value: i64, count: i64) -> i64:
    return logical_shift_right_i64(value, count) | logical_shift_left_i64(value, 64 - count)


@c_abi_export("pcc_digest_big_word")
def _big_word(data: c_ptr, offset: i64, size: i64) -> i64:
    word: i64 = 0
    index: i64 = 0
    while index < size:
        word = logical_shift_left_i64(word, 8) | (load_i8(data, offset + index) & 255)
        index = index + 1
    return word


@c_abi_export("pcc_sha256_transform")
def sha256_transform(context: c_ptr, block: c_ptr) -> None:
    constants = global_addr("pcc_sha256_round_constants")
    if sha256_compress_block(context, block, constants) != 0:
        return
    words = stack_alloc(512)
    index: i64 = 0
    while index < 16:
        offset: i64 = index * 4
        word: i64 = (
            ((load_i8(block, offset) & 255) * 0x1000000)
            | ((load_i8(block, offset + 1) & 255) * 0x10000)
            | ((load_i8(block, offset + 2) & 255) * 0x100)
            | (load_i8(block, offset + 3) & 255)
        )
        store_i64(words, index * 8, word)
        index = index + 1
    while index < 64:
        prior15: i64 = load_i64(words, (index - 15) * 8) & 0xFFFFFFFF
        prior2: i64 = load_i64(words, (index - 2) * 8) & 0xFFFFFFFF
        sigma0: i64 = (
            _rotr32(prior15, 7)
            ^ _rotr32(prior15, 18)
            ^ logical_shift_right_i64(prior15, 3)
        )
        sigma1: i64 = (
            _rotr32(prior2, 17)
            ^ _rotr32(prior2, 19)
            ^ logical_shift_right_i64(prior2, 10)
        )
        word = (
            load_i64(words, (index - 16) * 8)
            + sigma0
            + load_i64(words, (index - 7) * 8)
            + sigma1
        ) & 0xFFFFFFFF
        store_i64(words, index * 8, word)
        index = index + 1

    a: i64 = load_i32(context, 0) & 0xFFFFFFFF
    b: i64 = load_i32(context, 4) & 0xFFFFFFFF
    c: i64 = load_i32(context, 8) & 0xFFFFFFFF
    d: i64 = load_i32(context, 12) & 0xFFFFFFFF
    e: i64 = load_i32(context, 16) & 0xFFFFFFFF
    f: i64 = load_i32(context, 20) & 0xFFFFFFFF
    g: i64 = load_i32(context, 24) & 0xFFFFFFFF
    h: i64 = load_i32(context, 28) & 0xFFFFFFFF
    index = 0
    while index < 64:
        sigma1 = _rotr32(e, 6) ^ _rotr32(e, 11) ^ _rotr32(e, 25)
        choice: i64 = (e & f) ^ ((~e) & g)
        temp1: i64 = (
            h
            + sigma1
            + choice
            + (load_i32(constants, index * 4) & 0xFFFFFFFF)
            + load_i64(words, index * 8)
        ) & 0xFFFFFFFF
        sigma0 = _rotr32(a, 2) ^ _rotr32(a, 13) ^ _rotr32(a, 22)
        majority: i64 = (a & b) ^ (a & c) ^ (b & c)
        temp2: i64 = (sigma0 + majority) & 0xFFFFFFFF
        h = g
        g = f
        f = e
        e = (d + temp1) & 0xFFFFFFFF
        d = c
        c = b
        b = a
        a = (temp1 + temp2) & 0xFFFFFFFF
        index = index + 1
    store_i32(context, 0, (load_i32(context, 0) + a) & 0xFFFFFFFF)
    store_i32(context, 4, (load_i32(context, 4) + b) & 0xFFFFFFFF)
    store_i32(context, 8, (load_i32(context, 8) + c) & 0xFFFFFFFF)
    store_i32(context, 12, (load_i32(context, 12) + d) & 0xFFFFFFFF)
    store_i32(context, 16, (load_i32(context, 16) + e) & 0xFFFFFFFF)
    store_i32(context, 20, (load_i32(context, 20) + f) & 0xFFFFFFFF)
    store_i32(context, 24, (load_i32(context, 24) + g) & 0xFFFFFFFF)
    store_i32(context, 28, (load_i32(context, 28) + h) & 0xFFFFFFFF)


@c_abi_export("pcc_md5_transform")
def md5_transform(context: c_ptr, block: c_ptr) -> None:
    """RFC 1321 compression over one little-endian 64-byte block.

    Context: four i64 state words, byte count at 32, buffered length at 40,
    and 64 block bytes at 48. Compression uses unboxed machine operations.
    """
    words = stack_alloc(128)
    constants = global_addr("pcc_md5_round_constants")
    shifts = global_addr("pcc_md5_rotate_counts")
    index: i64 = 0
    while index < 16:
        offset: i64 = index * 4
        word: i64 = (
            (load_i8(block, offset) & 255)
            | ((load_i8(block, offset + 1) & 255) * 0x100)
            | ((load_i8(block, offset + 2) & 255) * 0x10000)
            | ((load_i8(block, offset + 3) & 255) * 0x1000000)
        )
        store_i64(words, index * 8, word)
        index = index + 1
    a: i64 = load_i64(context, 0) & 0xFFFFFFFF
    b: i64 = load_i64(context, 8) & 0xFFFFFFFF
    c: i64 = load_i64(context, 16) & 0xFFFFFFFF
    d: i64 = load_i64(context, 24) & 0xFFFFFFFF
    index = 0
    while index < 64:
        if index < 16:
            mixed: i64 = (b & c) | ((~b) & d)
            word_index: i64 = index
        elif index < 32:
            mixed = (d & b) | ((~d) & c)
            word_index = (5 * index + 1) & 15
        elif index < 48:
            mixed = b ^ c ^ d
            word_index = (3 * index + 5) & 15
        else:
            mixed = c ^ (b | (~d))
            word_index = (7 * index) & 15
        value: i64 = (
            a
            + mixed
            + load_i64(constants, index * 8)
            + load_i64(words, word_index * 8)
        ) & 0xFFFFFFFF
        rotated: i64 = _rotr32(value, 32 - load_i64(shifts, index * 8))
        prior_b: i64 = b
        b = (prior_b + rotated) & 0xFFFFFFFF
        a = d
        d = c
        c = prior_b
        index = index + 1
    store_i64(context, 0, (load_i64(context, 0) + a) & 0xFFFFFFFF)
    store_i64(context, 8, (load_i64(context, 8) + b) & 0xFFFFFFFF)
    store_i64(context, 16, (load_i64(context, 16) + c) & 0xFFFFFFFF)
    store_i64(context, 24, (load_i64(context, 24) + d) & 0xFFFFFFFF)


@c_abi_export("pcc_sha1_transform")
def sha1_transform(state: c_ptr, block: c_ptr) -> None:
    words = stack_alloc(640)
    index: i64 = 0
    while index < 16:
        store_i64(words, index * 8, _big_word(block, index * 4, 4))
        index = index + 1
    while index < 80:
        mixed: i64 = (load_i64(words, (index - 3) * 8) ^ load_i64(words, (index - 8) * 8)
                      ^ load_i64(words, (index - 14) * 8) ^ load_i64(words, (index - 16) * 8))
        store_i64(words, index * 8, _rotr32(mixed, 31))
        index = index + 1
    a: i64 = load_i32(state, 0) & 0xFFFFFFFF
    b: i64 = load_i32(state, 4) & 0xFFFFFFFF
    c: i64 = load_i32(state, 8) & 0xFFFFFFFF
    d: i64 = load_i32(state, 12) & 0xFFFFFFFF
    e: i64 = load_i32(state, 16) & 0xFFFFFFFF
    index = 0
    while index < 80:
        f: i64 = b ^ c ^ d
        k: i64 = 0x6ED9EBA1
        if index < 20:
            f = (b & c) | ((~b) & d)
            k = 0x5A827999
        elif index >= 60:
            k = 0xCA62C1D6
        elif index >= 40:
            f = (b & c) | (b & d) | (c & d)
            k = 0x8F1BBCDC
        mixed = (_rotr32(a, 27) + (f & 0xFFFFFFFF) + e + k + load_i64(words, index * 8)) & 0xFFFFFFFF
        e = d
        d = c
        c = _rotr32(b, 2)
        b = a
        a = mixed
        index = index + 1
    store_i32(state, 0, (load_i32(state, 0) + a) & 0xFFFFFFFF)
    store_i32(state, 4, (load_i32(state, 4) + b) & 0xFFFFFFFF)
    store_i32(state, 8, (load_i32(state, 8) + c) & 0xFFFFFFFF)
    store_i32(state, 12, (load_i32(state, 12) + d) & 0xFFFFFFFF)
    store_i32(state, 16, (load_i32(state, 16) + e) & 0xFFFFFFFF)


@c_abi_export("pcc_sha512_transform")
def sha512_transform(state: c_ptr, block: c_ptr) -> None:
    words = stack_alloc(640)
    constants = global_addr("pcc_sha512_round_constants")
    index: i64 = 0
    while index < 16:
        store_i64(words, index * 8, _big_word(block, index * 8, 8))
        index = index + 1
    while index < 80:
        near: i64 = load_i64(words, (index - 15) * 8)
        last: i64 = load_i64(words, (index - 2) * 8)
        low: i64 = _rotr64(near, 1) ^ _rotr64(near, 8) ^ logical_shift_right_i64(near, 7)
        high: i64 = _rotr64(last, 19) ^ _rotr64(last, 61) ^ logical_shift_right_i64(last, 6)
        store_i64(words, index * 8,
                  load_i64(words, (index - 16) * 8) + low + load_i64(words, (index - 7) * 8) + high)
        index = index + 1
    a: i64 = load_i64(state, 0)
    b: i64 = load_i64(state, 8)
    c: i64 = load_i64(state, 16)
    d: i64 = load_i64(state, 24)
    e: i64 = load_i64(state, 32)
    f: i64 = load_i64(state, 40)
    g: i64 = load_i64(state, 48)
    h: i64 = load_i64(state, 56)
    index = 0
    while index < 80:
        high = _rotr64(e, 14) ^ _rotr64(e, 18) ^ _rotr64(e, 41)
        first: i64 = (h + high + ((e & f) ^ ((~e) & g))
                      + load_i64(constants, index * 8) + load_i64(words, index * 8))
        low = _rotr64(a, 28) ^ _rotr64(a, 34) ^ _rotr64(a, 39)
        second: i64 = low + ((a & b) ^ (a & c) ^ (b & c))
        h = g
        g = f
        f = e
        e = d + first
        d = c
        c = b
        b = a
        a = first + second
        index = index + 1
    store_i64(state, 0, load_i64(state, 0) + a)
    store_i64(state, 8, load_i64(state, 8) + b)
    store_i64(state, 16, load_i64(state, 16) + c)
    store_i64(state, 24, load_i64(state, 24) + d)
    store_i64(state, 32, load_i64(state, 32) + e)
    store_i64(state, 40, load_i64(state, 40) + f)
    store_i64(state, 48, load_i64(state, 48) + g)
    store_i64(state, 56, load_i64(state, 56) + h)


@c_abi_typed_export("pcc_digest_size", "i64", ("i64",))
def digest_size(kind: i64) -> i64:
    """The bytes of a result, or 0 for an unknown kind."""
    if kind == 1:
        return 16
    if kind == 2:
        return 20
    if kind == 3:
        return 28
    if kind == 4:
        return 32
    if kind == 5:
        return 48
    if kind == 6:
        return 64
    return 0


@c_abi_typed_export("pcc_digest_init", "void", ("ptr", "i64"))
def init(context: c_ptr, kind: i64) -> None:
    memset(context, 0, CONTEXT)
    store_i64(context, 208, kind)
    index: i64 = 0
    while index < 8:
        if kind == 1:
            if index < 4:
                store_i64(context, index * 8, load_i32(global_addr("pcc_digest_words_32"), index * 4) & 0xFFFFFFFF)
        elif kind < 5:
            store_i32(context, index * 4, load_i32(global_addr("pcc_digest_words_32"), ((kind - 2) * 8 + index) * 4))
        else:
            store_i64(context, index * 8, load_i64(global_addr("pcc_digest_words_64"), ((kind - 5) * 8 + index) * 8))
        index += 1


@c_abi_export("pcc_digest_block")
def compress(context: c_ptr, block: c_ptr, kind: i64) -> None:
    if kind == 1:
        md5_transform(context, block)
    elif kind == 2:
        sha1_transform(context, block)
    elif kind < 5:
        sha256_transform(context, block)
    else:
        sha512_transform(context, block)


@c_abi_typed_export("pcc_digest_update", "void", ("ptr", "ptr", "i64"))
def update(context: c_ptr, data: c_ptr, size: i64) -> None:
    kind: i64 = load_i64(context, 208)
    whole: i64 = 64
    if kind > 4:
        whole = 128
    waiting: i64 = load_i64(context, 72)
    at: i64 = 0
    store_i64(context, 64, load_i64(context, 64) + size)
    if waiting > 0:
        at = whole - waiting
        if at > size:
            at = size
        memcpy(ptr_add(context, 80 + waiting), data, at)
        waiting += at
        if waiting == whole:
            compress(context, ptr_add(context, 80), kind)
            waiting = 0
    if waiting == 0:
        while size - at >= whole:
            compress(context, ptr_add(data, at), kind)
            at += whole
        waiting = size - at
        if waiting > 0:
            memcpy(ptr_add(context, 80), ptr_add(data, at), waiting)
    store_i64(context, 72, waiting)


@c_abi_typed_export("pcc_digest_final", "i64", ("ptr", "ptr"))
def final(context: c_ptr, out: c_ptr) -> i64:
    """Write the result, and how many bytes it has. The context needs `init` before it can be used again."""
    kind: i64 = load_i64(context, 208)
    whole: i64 = 64
    if kind > 4:
        whole = 128
    waiting: i64 = load_i64(context, 72)
    block = ptr_add(context, 80)
    store_i8(block, waiting, 128)
    waiting += 1
    if waiting > whole - (whole >> 3):
        memset(ptr_add(block, waiting), 0, whole - waiting)
        compress(context, block, kind)
        waiting = 0
    memset(ptr_add(block, waiting), 0, whole - waiting)
    total: i64 = load_i64(context, 64)
    bits: i64 = total << 3
    index: i64 = 0
    while index < 8:
        byte: i64 = logical_shift_right_i64(bits, index * 8) & 255
        if kind == 1:
            store_i8(block, 56 + index, byte)
        else:
            store_i8(block, whole - 1 - index, byte)
        index += 1
    if kind > 4:
        store_i8(block, whole - 9, logical_shift_right_i64(total, 61))
    compress(context, block, kind)
    size: i64 = digest_size(kind)
    index = 0
    while index < size:
        if kind == 1:
            byte = logical_shift_right_i64(load_i64(context, (index >> 2) * 8), (index & 3) * 8)
        elif kind < 5:
            byte = logical_shift_right_i64(load_i32(context, index & -4) & 0xFFFFFFFF, 24 - (index & 3) * 8)
        else:
            byte = logical_shift_right_i64(load_i64(context, index & -8), 56 - (index & 7) * 8)
        store_i8(out, index, byte & 255)
        index += 1
    return size


@c_abi_typed_export("pcc_hmac_init", "void", ("ptr", "i64", "ptr", "i64"))
def hmac_init(context: c_ptr, kind: i64, key: c_ptr, size: i64) -> None:
    """RFC 2104. Then `pcc_digest_update` takes the message and `pcc_hmac_final` ends it."""
    outer = ptr_add(context, CONTEXT)
    block = stack_alloc(128)
    memset(block, 0, 128)
    whole: i64 = 64
    if kind > 4:
        whole = 128
    if size > whole:
        init(context, kind)
        update(context, key, size)
        final(context, block)
    else:
        memcpy(block, key, size)
    index: i64 = 0
    while index < whole:
        store_i8(block, index, (load_i8(block, index) ^ 0x36) & 255)
        index += 1
    init(context, kind)
    update(context, block, whole)
    index = 0
    while index < whole:
        store_i8(block, index, (load_i8(block, index) ^ 0x36 ^ 0x5C) & 255)
        index += 1
    init(outer, kind)
    update(outer, block, whole)


@c_abi_typed_export("pcc_hmac_final", "i64", ("ptr", "ptr"))
def hmac_final(context: c_ptr, out: c_ptr) -> i64:
    outer = ptr_add(context, CONTEXT)
    inner = stack_alloc(64)
    size: i64 = final(context, inner)
    update(outer, inner, size)
    return final(outer, out)
