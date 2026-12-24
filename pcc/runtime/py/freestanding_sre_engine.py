#
# Secret Labs' Regular Expression Engine
#
# regular expression matching engine
#
# Ported from CPython's Modules/_sre/sre_lib.h:
# Copyright (c) 1997-2001 by Secret Labs AB.  All rights reserved.
#
# This version of the SRE library can be redistributed under CNRI's
# Python 1.6 license.  For any other use, please contact Secret Labs
# AB (info@pythonware.com).
#
# Portions of this engine have been developed in cooperation with
# CNRI.  Hewlett-Packard provided funding for 1.6 integration and
# other compatibility work.
#

"""The matching engine behind ``re``: it runs the code that ``re._compiler`` writes.

CPython compiles a regular expression in Python (``re._parser`` and
``re._compiler``) and runs the resulting words in C (``Modules/_sre``). pcc
ships the same Python half (``pcc/stdlib/re``), and this module is the other
half. ``pcc/stdlib/_sre.py`` wraps it in Pattern and Match objects.

The code is an array of unsigned 32-bit words with the opcode numbers of
``re/_constants.py``. The subject is an array of characters that are one byte
wide (``bytes`` and ASCII ``str``) or four (any other ``str``, as code points).
Positions are character indexes; -1 is an unset group mark.

Backtracking keeps its frames and the saved group marks in two growing heap
blocks, so the length of the subject does not limit it. This module sees no
object: the caller keeps the code and the characters alive.
"""

from pcc import i64
from pcc.extern import c_abi_export, c_int32, c_void, extern
from pcc.unsafe import (
    free,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memcpy,
    null,
    ptr_add,
    ptr_is_null,
    realloc,
    stack_alloc,
    store_i64,
    store_ptr,
)

__pcc_freestanding__ = True

unicode_is_alpha = extern("_PyUnicode_IsAlpha", (c_int32,), c_int32)
unicode_is_decimal = extern("_PyUnicode_IsDecimalDigit", (c_int32,), c_int32)
unicode_is_digit = extern("_PyUnicode_IsDigit", (c_int32,), c_int32)
unicode_is_numeric = extern("_PyUnicode_IsNumeric", (c_int32,), c_int32)
unicode_is_space = extern("_PyUnicode_IsWhitespace", (c_int32,), c_int32)
unicode_to_lower = extern("_PyUnicode_ToLowercase", (c_int32,), c_int32)
unicode_to_upper = extern("_PyUnicode_ToUppercase", (c_int32,), c_int32)
thread_safepoint = extern("pcc_thread_safepoint", (), c_void)

# Opcodes, in the order of OPCODES in re/_constants.py.
_FAILURE = 0
_SUCCESS = 1
_ANY = 2
_ANY_ALL = 3
_ASSERT = 4
_ASSERT_NOT = 5
_AT = 6
_BRANCH = 7
_CATEGORY = 8
_CHARSET = 9
_BIGCHARSET = 10
_GROUPREF = 11
_GROUPREF_EXISTS = 12
_IN = 13
_INFO = 14
_JUMP = 15
_LITERAL = 16
_MARK = 17
_MAX_UNTIL = 18
_MIN_UNTIL = 19
_NOT_LITERAL = 20
_NEGATE = 21
_RANGE = 22
_REPEAT = 23
_REPEAT_ONE = 24
_MIN_REPEAT_ONE = 26
_ATOMIC_GROUP = 27
_POSSESSIVE_REPEAT = 28
_POSSESSIVE_REPEAT_ONE = 29
_GROUPREF_IGNORE = 30
_IN_IGNORE = 31
_LITERAL_IGNORE = 32
_NOT_LITERAL_IGNORE = 33
_GROUPREF_LOC_IGNORE = 34
_IN_LOC_IGNORE = 35
_LITERAL_LOC_IGNORE = 36
_NOT_LITERAL_LOC_IGNORE = 37
_GROUPREF_UNI_IGNORE = 38
_IN_UNI_IGNORE = 39
_LITERAL_UNI_IGNORE = 40
_NOT_LITERAL_UNI_IGNORE = 41
_RANGE_UNI_IGNORE = 42

_MAXREPEAT: i64 = 4294967295
_INFO_PREFIX = 1
_INFO_LITERAL = 2
_INFO_CHARSET = 4

# The state of one subject: 8-byte fields at these offsets.
_TEXT = 0
_WIDTH = 8
_END = 16
_START = 24
_PTR = 32
_LASTMARK = 40
_LASTINDEX = 48
_MARKS = 56
_REPEAT_TOP = 64
_FULL = 72
_ADVANCE = 80
_FRAMES = 88
_FRAMES_BYTES = 96
_DATA = 104
_DATA_BYTES = 112
_DATA_TOP = 120
_REPEATS_FREE = 128
_REPEATS_ALL = 136
_STATE_BYTES = 144

# One backtracking frame.
_F_PTR = 0
_F_PC = 8
_F_COUNT = 16
_F_LASTMARK = 24
_F_LASTINDEX = 32
_F_JUMP = 40
_F_TOP = 48
_F_REPEAT = 56
_F_SAVED = 64
_FRAME_BYTES = 72

# One active REPEAT.
_R_COUNT = 0
_R_PC = 8
_R_LAST = 16
_R_PREVIOUS = 24
_R_ALL = 32
_REPEAT_BYTES = 40

# Where a frame continues in its caller.
_J_BRANCH = 1
_J_REPEAT_ONE = 2
_J_MIN_REPEAT_ONE = 3
_J_REPEAT = 4
_J_MAX_UNTIL_1 = 5
_J_MAX_UNTIL_2 = 6
_J_MAX_UNTIL_3 = 7
_J_MIN_UNTIL_1 = 8
_J_MIN_UNTIL_2 = 9
_J_MIN_UNTIL_3 = 10
_J_POSSESSIVE_1 = 11
_J_POSSESSIVE_2 = 12
_J_ASSERT = 13
_J_ASSERT_NOT = 14
_J_ATOMIC = 15

# Work that the dispatcher and a return from a frame share.
_S_NONE = 0
_S_BRANCH = 1
_S_REPEAT_ONE = 2
_S_MIN_REPEAT_ONE = 3
_S_POSSESSIVE = 4

_NO_MEMORY: i64 = -9


@c_abi_export("pcc_sre_core_word")
def _word(code, pc: i64) -> i64:
    return load_i32(code, pc * 4) & 4294967295


@c_abi_export("pcc_sre_core_char")
def _char(text, width: i64, index: i64) -> i64:
    if width == 1:
        return load_i8(text, index) & 255
    return load_i32(text, index * 4)


@c_abi_export("pcc_sre_core_is_word_ascii")
def _is_word_ascii(ch: i64) -> i64:
    if ch >= 97:
        if ch <= 122:
            return 1
        return 0
    if ch >= 65:
        if ch <= 90 or ch == 95:
            return 1
        return 0
    if ch >= 48 and ch <= 57:
        return 1
    return 0


@c_abi_export("pcc_sre_core_is_word")
def _is_word(ch: i64) -> i64:
    if ch < 128:
        return _is_word_ascii(ch)
    if unicode_is_alpha(ch) != 0 or unicode_is_decimal(ch) != 0:
        return 1
    if unicode_is_digit(ch) != 0 or unicode_is_numeric(ch) != 0:
        return 1
    return 0


@c_abi_export("pcc_sre_core_is_space_ascii")
def _is_space_ascii(ch: i64) -> i64:
    if ch == 32 or (ch >= 9 and ch <= 13):
        return 1
    return 0


@c_abi_export("pcc_sre_core_category")
def _category(category: i64, ch: i64) -> i64:
    # Each property is followed by its complement.
    kind: i64 = category >> 1
    found: i64 = 0
    if kind == 7:
        found = _is_word(ch)
    elif kind == 6:
        if ch < 128:
            if _is_space_ascii(ch) != 0 or (ch >= 28 and ch <= 31):
                found: i64 = 1
        elif unicode_is_space(ch) != 0:
            found: i64 = 1
    elif kind == 5:
        if ch < 128:
            if ch >= 48 and ch <= 57:
                found: i64 = 1
        elif unicode_is_decimal(ch) != 0:
            found: i64 = 1
    elif kind == 2 or kind == 4:
        # The locale is always "C": its letters are the ASCII ones.
        found = _is_word_ascii(ch)
    elif kind == 1:
        found = _is_space_ascii(ch)
    elif kind == 0:
        if ch >= 48 and ch <= 57:
            found: i64 = 1
    elif kind == 3:
        if ch == 10:
            found: i64 = 1
    elif (ch >= 10 and ch <= 13) or (ch >= 28 and ch <= 30):
        found: i64 = 1
    elif ch == 133 or ch == 8232 or ch == 8233:
        found: i64 = 1
    return found ^ (category & 1)


@c_abi_export("pcc_sre_core_lower_ascii")
def _lower_ascii(ch: i64) -> i64:
    if ch >= 65 and ch <= 90:
        return ch + 32
    return ch


@c_abi_export("pcc_sre_core_upper_ascii")
def _upper_ascii(ch: i64) -> i64:
    if ch >= 97 and ch <= 122:
        return ch - 32
    return ch


@c_abi_export("pcc_sre_core_lower_unicode")
def _lower_unicode(ch: i64) -> i64:
    if ch < 128:
        return _lower_ascii(ch)
    return unicode_to_lower(ch)


@c_abi_export("pcc_sre_core_charset")
def _charset(code, pc: i64, ch: i64) -> i64:
    ok: i64 = 1
    while True:
        op: i64 = _word(code, pc)
        pc = pc + 1
        if op == _RANGE:
            if _word(code, pc) <= ch and ch <= _word(code, pc + 1):
                return ok
            pc = pc + 2
        elif op == _LITERAL:
            if ch == _word(code, pc):
                return ok
            pc = pc + 1
        elif op == _CATEGORY:
            if _category(_word(code, pc), ch) != 0:
                return ok
            pc = pc + 1
        elif op == _CHARSET:
            if ch < 256 and (_word(code, pc + (ch >> 5)) >> (ch & 31)) & 1 != 0:
                return ok
            pc = pc + 8
        elif op == _NEGATE:
            ok = 1 - ok
        elif op == _RANGE_UNI_IGNORE:
            low: i64 = _word(code, pc)
            high: i64 = _word(code, pc + 1)
            if low <= ch and ch <= high:
                return ok
            upper: i64 = unicode_to_upper(ch)
            if low <= upper and upper <= high:
                return ok
            pc = pc + 2
        elif op == _BIGCHARSET:
            count: i64 = _word(code, pc)
            pc = pc + 1
            if ch < 65536:
                block: i64 = load_i8(code, pc * 4 + (ch >> 8)) & 255
                bit: i64 = block * 256 + (ch & 255)
                if (_word(code, pc + 64 + (bit >> 5)) >> (bit & 31)) & 1 != 0:
                    return ok
            pc = pc + 64 + count * 8
        else:
            return 1 - ok


@c_abi_export("pcc_sre_core_charset_locale")
def _charset_locale(code, pc: i64, ch: i64) -> i64:
    """Match both cases of ``ch`` against every member of the set.

    Testing the whole set once for each case would apply its negation before
    the case closure instead of after it, so that ``[^bc]`` matched ``B``.
    A bytes pattern has no _BIGCHARSET or _RANGE_UNI_IGNORE member.
    """
    lower: i64 = _lower_ascii(ch)
    upper: i64 = _upper_ascii(ch)
    if upper == lower:
        return _charset(code, pc, lower)
    ok: i64 = 1
    while True:
        op: i64 = _word(code, pc)
        pc = pc + 1
        if op == _LITERAL:
            literal: i64 = _word(code, pc)
            if lower == literal or upper == literal:
                return ok
            pc = pc + 1
        elif op == _RANGE:
            low: i64 = _word(code, pc)
            high: i64 = _word(code, pc + 1)
            if (low <= lower and lower <= high) or (low <= upper and upper <= high):
                return ok
            pc = pc + 2
        elif op == _CATEGORY:
            category: i64 = _word(code, pc)
            if _category(category, lower) != 0 or _category(category, upper) != 0:
                return ok
            pc = pc + 1
        elif op == _CHARSET:
            # Both cases are ASCII letters, inside the 256-bit map.
            if (_word(code, pc + (lower >> 5)) >> (lower & 31)) & 1 != 0:
                return ok
            if (_word(code, pc + (upper >> 5)) >> (upper & 31)) & 1 != 0:
                return ok
            pc = pc + 8
        elif op == _NEGATE:
            ok = 1 - ok
        else:
            return 1 - ok


@c_abi_export("pcc_sre_core_one")
def _one(code, pc: i64, ch: i64) -> i64:
    """Does the single-character item at ``pc`` accept ``ch``?"""
    op: i64 = _word(code, pc)
    if op == _LITERAL:
        if ch == _word(code, pc + 1):
            return 1
        return 0
    if op == _IN:
        return _charset(code, pc + 2, ch)
    if op == _ANY:
        if ch != 10:
            return 1
        return 0
    if op == _ANY_ALL:
        return 1
    if op == _NOT_LITERAL:
        if ch != _word(code, pc + 1):
            return 1
        return 0
    if op == _CATEGORY:
        return _category(_word(code, pc + 1), ch)
    if op == _LITERAL_UNI_IGNORE:
        if _lower_unicode(ch) == _word(code, pc + 1):
            return 1
        return 0
    if op == _IN_UNI_IGNORE:
        return _charset(code, pc + 2, _lower_unicode(ch))
    if op == _NOT_LITERAL_UNI_IGNORE:
        if _lower_unicode(ch) != _word(code, pc + 1):
            return 1
        return 0
    if op == _LITERAL_IGNORE:
        if _lower_ascii(ch) == _word(code, pc + 1):
            return 1
        return 0
    if op == _IN_IGNORE:
        return _charset(code, pc + 2, _lower_ascii(ch))
    if op == _NOT_LITERAL_IGNORE:
        if _lower_ascii(ch) != _word(code, pc + 1):
            return 1
        return 0
    if op == _LITERAL_LOC_IGNORE:
        if _lower_ascii(ch) == _lower_ascii(_word(code, pc + 1)):
            return 1
        return 0
    if op == _IN_LOC_IGNORE:
        return _charset_locale(code, pc + 2, ch)
    # _NOT_LITERAL_LOC_IGNORE is the only one left.
    if _lower_ascii(ch) != _lower_ascii(_word(code, pc + 1)):
        return 1
    return 0


@c_abi_export("pcc_sre_core_run_length")
def _run_length(text, width: i64, end: i64, code, pc: i64, ptr: i64, most: i64) -> i64:
    """How many of the next characters, ``most`` at the most, does one item accept?"""
    first: i64 = ptr
    if most != _MAXREPEAT and most < end - ptr:
        end = ptr + most
    op: i64 = _word(code, pc)
    if op == _ANY_ALL:
        return end - ptr
    if op == _IN:
        while ptr < end and _charset(code, pc + 2, _char(text, width, ptr)) != 0:
            ptr = ptr + 1
        return ptr - first
    if op == _ANY:
        while ptr < end and _char(text, width, ptr) != 10:
            ptr = ptr + 1
        return ptr - first
    if op == _LITERAL or op == _NOT_LITERAL:
        literal: i64 = _word(code, pc + 1)
        if op == _LITERAL:
            while ptr < end and _char(text, width, ptr) == literal:
                ptr = ptr + 1
        else:
            while ptr < end and _char(text, width, ptr) != literal:
                ptr = ptr + 1
        return ptr - first
    while ptr < end and _one(code, pc, _char(text, width, ptr)) != 0:
        ptr = ptr + 1
    return ptr - first


@c_abi_export("pcc_sre_core_at")
def _at(text, width: i64, end: i64, ptr: i64, where: i64) -> i64:
    if where == 0 or where == 2:
        if ptr == 0:
            return 1
        return 0
    if where == 1:
        if ptr == 0:
            return 1
        if _char(text, width, ptr - 1) == 10:
            return 1
        return 0
    if where == 5:
        if ptr == end:
            return 1
        if ptr + 1 != end:
            return 0
        if _char(text, width, ptr) == 10:
            return 1
        return 0
    if where == 6:
        if ptr == end:
            return 1
        if _char(text, width, ptr) == 10:
            return 1
        return 0
    if where == 7:
        if ptr == end:
            return 1
        return 0
    # A word boundary, or its complement in the odd codes.
    before: i64 = 0
    after: i64 = 0
    if ptr > 0:
        ch: i64 = _char(text, width, ptr - 1)
        if where >= 10:
            before = _is_word(ch)
        else:
            before = _is_word_ascii(ch)
    if ptr < end:
        ch = _char(text, width, ptr)
        if where >= 10:
            after = _is_word(ch)
        else:
            after = _is_word_ascii(ch)
    if where == 3 or where == 8 or where == 10:
        if before != after:
            return 1
        return 0
    if before == after:
        return 1
    return 0


@c_abi_export("pcc_sre_core_same_group")
def _same_group(text, width: i64, end: i64, ptr: i64, low: i64, high: i64, op: i64) -> i64:
    """The end of a repetition of text[low:high] at ``ptr``, or -1."""
    if high - low > end - ptr:
        return -1
    while low < high:
        left: i64 = _char(text, width, ptr)
        right: i64 = _char(text, width, low)
        if left != right:
            if op == _GROUPREF:
                return -1
            if op == _GROUPREF_UNI_IGNORE:
                if _lower_unicode(left) != _lower_unicode(right):
                    return -1
            elif _lower_ascii(left) != _lower_ascii(right):
                return -1
        low = low + 1
        ptr = ptr + 1
    return ptr


@c_abi_export("pcc_sre_core_grow")
def _grow(state, block: i64, size: i64, needed: i64) -> i64:
    """Make the heap block at field ``block`` hold ``needed`` bytes."""
    have: i64 = load_i64(state, size)
    if needed <= have:
        return 0
    want: i64 = have * 2
    if want < 4096:
        want: i64 = 4096
    while want < needed:
        want = want * 2
    fresh = realloc(load_ptr(state, block), want)
    if ptr_is_null(fresh) != 0:
        return -1
    store_ptr(state, block, fresh)
    store_i64(state, size, want)
    return 0


@c_abi_export("pcc_sre_core_marks_push")
def _marks_push(state, lastmark: i64) -> i64:
    if lastmark < 0:
        return 0
    size: i64 = (lastmark + 1) * 8
    top: i64 = load_i64(state, _DATA_TOP)
    if _grow(state, _DATA, _DATA_BYTES, top + size) != 0:
        return -1
    memcpy(ptr_add(load_ptr(state, _DATA), top), load_ptr(state, _MARKS), size)
    store_i64(state, _DATA_TOP, top + size)
    return 0


@c_abi_export("pcc_sre_core_marks_drop")
def _marks_drop(state, lastmark: i64) -> None:
    if lastmark >= 0:
        store_i64(state, _DATA_TOP, load_i64(state, _DATA_TOP) - (lastmark + 1) * 8)


@c_abi_export("pcc_sre_core_marks_load")
def _marks_load(state, lastmark: i64) -> None:
    """Copy the saved marks back and keep them saved."""
    if lastmark >= 0:
        size: i64 = (lastmark + 1) * 8
        top: i64 = load_i64(state, _DATA_TOP)
        memcpy(load_ptr(state, _MARKS), ptr_add(load_ptr(state, _DATA), top - size), size)


@c_abi_export("pcc_sre_core_repeat_open")
def _repeat_open(state, pc: i64):
    repeat = load_ptr(state, _REPEATS_FREE)
    if ptr_is_null(repeat) == 0:
        store_ptr(state, _REPEATS_FREE, load_ptr(repeat, _R_PREVIOUS))
    else:
        repeat = malloc(_REPEAT_BYTES)
        if ptr_is_null(repeat) != 0:
            return repeat
        store_ptr(repeat, _R_ALL, load_ptr(state, _REPEATS_ALL))
        store_ptr(state, _REPEATS_ALL, repeat)
    store_i64(repeat, _R_COUNT, -1)
    store_i64(repeat, _R_PC, pc)
    store_i64(repeat, _R_LAST, -1)
    store_ptr(repeat, _R_PREVIOUS, load_ptr(state, _REPEAT_TOP))
    store_ptr(state, _REPEAT_TOP, repeat)
    return repeat


@c_abi_export("pcc_sre_core_repeat_close")
def _repeat_close(state, repeat) -> None:
    store_ptr(state, _REPEAT_TOP, load_ptr(repeat, _R_PREVIOUS))
    store_ptr(repeat, _R_PREVIOUS, load_ptr(state, _REPEATS_FREE))
    store_ptr(state, _REPEATS_FREE, repeat)


@c_abi_export("pcc_sre_core_settle")
def _settle(state) -> None:
    """Forget the frames of a finished match; its marks and position stay."""
    store_i64(state, _DATA_TOP, 0)
    store_ptr(state, _REPEAT_TOP, null())
    store_ptr(state, _REPEATS_FREE, null())
    repeat = load_ptr(state, _REPEATS_ALL)
    while ptr_is_null(repeat) == 0:
        store_ptr(repeat, _R_PREVIOUS, load_ptr(state, _REPEATS_FREE))
        store_ptr(state, _REPEATS_FREE, repeat)
        repeat = load_ptr(repeat, _R_ALL)


@c_abi_export("pcc_sre_core_match")
def _match(state, code, pc: i64) -> i64:
    """Match the code at ``pc`` at the position of the state.

    1 is a match, 0 none, and a negative number an error. A match leaves its
    end in the state's position.
    """
    text = load_ptr(state, _TEXT)
    width: i64 = load_i64(state, _WIDTH)
    end: i64 = load_i64(state, _END)
    marks = load_ptr(state, _MARKS)
    if _grow(state, _FRAMES, _FRAMES_BYTES, _FRAME_BYTES) != 0:
        return _NO_MEMORY
    offset: i64 = 0
    frame = load_ptr(state, _FRAMES)
    store_i64(frame, _F_JUMP, 0)
    store_i64(frame, _F_TOP, 1)
    ptr: i64 = load_i64(state, _PTR)
    result: i64 = 0
    returning: i64 = 0
    steps: i64 = 0
    while True:
        steps = steps + 1
        if steps & 65535 == 0:
            # Another thread may wait for this one.
            thread_safepoint()
        # A call runs the code at ``target`` in a new frame and comes back here
        # with ``returning`` set and its answer in ``result``.
        call: i64 = 0
        target: i64 = 0
        top: i64 = load_i64(frame, _F_TOP)
        step: i64 = _S_NONE
        count: i64 = 0
        if returning != 0:
            if offset == 0:
                return result
            jump: i64 = load_i64(frame, _F_JUMP)
            offset = offset - _FRAME_BYTES
            frame = ptr_add(load_ptr(state, _FRAMES), offset)
            ptr = load_i64(frame, _F_PTR)
            pc = load_i64(frame, _F_PC)
            count = load_i64(frame, _F_COUNT)
            top = load_i64(frame, _F_TOP)
            if jump == _J_BRANCH or jump == _J_REPEAT_ONE or jump == _J_MIN_REPEAT_ONE:
                saved: i64 = load_i64(frame, _F_LASTMARK)
                inside: i64 = 0
                if ptr_is_null(load_ptr(state, _REPEAT_TOP)) == 0:
                    inside: i64 = 1
                if result != 0:
                    if inside != 0:
                        _marks_drop(state, saved)
                else:
                    if inside != 0:
                        _marks_load(state, saved)
                    store_i64(state, _LASTMARK, saved)
                    store_i64(state, _LASTINDEX, load_i64(frame, _F_LASTINDEX))
                    returning: i64 = 0
                    if jump == _J_BRANCH:
                        pc = pc + _word(code, pc)
                        step: i64 = _S_BRANCH
                    elif jump == _J_REPEAT_ONE:
                        ptr = ptr - 1
                        count = count - 1
                        step: i64 = _S_REPEAT_ONE
                    elif ptr < end and _one(code, pc + 3, _char(text, width, ptr)) != 0:
                        ptr = ptr + 1
                        count = count + 1
                        step: i64 = _S_MIN_REPEAT_ONE
                    else:
                        if inside != 0:
                            _marks_drop(state, saved)
                        returning: i64 = 1
            elif jump == _J_REPEAT:
                _repeat_close(state, load_ptr(frame, _F_REPEAT))
            elif jump == _J_ASSERT:
                if result != 0:
                    returning: i64 = 0
                    pc = pc + _word(code, pc)
            elif jump == _J_ASSERT_NOT:
                saved = load_i64(frame, _F_LASTMARK)
                inside: i64 = 0
                if ptr_is_null(load_ptr(state, _REPEAT_TOP)) == 0:
                    inside: i64 = 1
                if result != 0:
                    if inside != 0:
                        _marks_drop(state, saved)
                    result: i64 = 0
                else:
                    if inside != 0:
                        _marks_load(state, saved)
                        _marks_drop(state, saved)
                    store_i64(state, _LASTMARK, saved)
                    store_i64(state, _LASTINDEX, load_i64(frame, _F_LASTINDEX))
                    returning: i64 = 0
                    pc = pc + _word(code, pc)
            elif jump == _J_ATOMIC:
                if result != 0:
                    returning: i64 = 0
                    pc = pc + _word(code, pc)
                    ptr = load_i64(state, _PTR)
            elif jump == _J_POSSESSIVE_1:
                if result == 0:
                    _repeat_close(state, load_ptr(frame, _F_REPEAT))
                else:
                    returning: i64 = 0
                    count = count + 1
                    step: i64 = _S_POSSESSIVE
            elif jump == _J_POSSESSIVE_2:
                returning: i64 = 0
                saved = load_i64(frame, _F_LASTMARK)
                step: i64 = _S_POSSESSIVE
                if result == 0:
                    _marks_load(state, saved)
                    store_i64(state, _LASTMARK, saved)
                    store_i64(state, _LASTINDEX, load_i64(frame, _F_LASTINDEX))
                    # Standing where the last attempt began ends the loop.
                    store_i64(state, _PTR, load_i64(frame, _F_SAVED))
                else:
                    count = count + 1
                _marks_drop(state, saved)
            else:
                repeat = load_ptr(frame, _F_REPEAT)
                if jump == _J_MAX_UNTIL_1 or jump == _J_MIN_UNTIL_1:
                    if result == 0:
                        store_i64(repeat, _R_COUNT, count - 1)
                elif jump == _J_MAX_UNTIL_3:
                    store_ptr(state, _REPEAT_TOP, repeat)
                elif jump == _J_MIN_UNTIL_3:
                    store_i64(repeat, _R_LAST, load_i64(frame, _F_SAVED))
                    if result == 0:
                        store_i64(repeat, _R_COUNT, count - 1)
                elif jump == _J_MAX_UNTIL_2:
                    store_i64(repeat, _R_LAST, load_i64(frame, _F_SAVED))
                    saved = load_i64(frame, _F_LASTMARK)
                    if result == 0:
                        _marks_load(state, saved)
                        store_i64(state, _LASTMARK, saved)
                        store_i64(state, _LASTINDEX, load_i64(frame, _F_LASTINDEX))
                        store_i64(repeat, _R_COUNT, count - 1)
                        # No further item fits here. The tail has to.
                        store_ptr(state, _REPEAT_TOP, load_ptr(repeat, _R_PREVIOUS))
                        returning: i64 = 0
                        call: i64 = _J_MAX_UNTIL_3
                        target = pc
                    _marks_drop(state, saved)
                else:
                    # _J_MIN_UNTIL_2: the tail was tried first.
                    store_ptr(state, _REPEAT_TOP, repeat)
                    saved = load_i64(frame, _F_LASTMARK)
                    inside: i64 = 0
                    if ptr_is_null(load_ptr(repeat, _R_PREVIOUS)) == 0:
                        inside: i64 = 1
                    if result == 0:
                        if inside != 0:
                            _marks_load(state, saved)
                        store_i64(state, _LASTMARK, saved)
                        store_i64(state, _LASTINDEX, load_i64(frame, _F_LASTINDEX))
                        most: i64 = _word(code, load_i64(repeat, _R_PC) + 2)
                        last: i64 = load_i64(repeat, _R_LAST)
                        if (count < most or most == _MAXREPEAT) and ptr != last:
                            store_i64(repeat, _R_COUNT, count)
                            store_i64(frame, _F_SAVED, last)
                            store_i64(repeat, _R_LAST, ptr)
                            returning: i64 = 0
                            call: i64 = _J_MIN_UNTIL_3
                            target = load_i64(repeat, _R_PC) + 3
                    if inside != 0:
                        _marks_drop(state, saved)
        else:
            op: i64 = _word(code, pc)
            pc = pc + 1
            if op == _LITERAL:
                if ptr < end and _char(text, width, ptr) == _word(code, pc):
                    pc = pc + 1
                    ptr = ptr + 1
                else:
                    returning: i64 = 1
                    result: i64 = 0
            elif op == _IN:
                if ptr < end and _charset(code, pc + 1, _char(text, width, ptr)) != 0:
                    pc = pc + _word(code, pc)
                    ptr = ptr + 1
                else:
                    returning: i64 = 1
                    result: i64 = 0
            elif op == _SUCCESS:
                if top != 0:
                    if (load_i64(state, _FULL) != 0 and ptr != end) or (
                        load_i64(state, _ADVANCE) != 0
                        and ptr == load_i64(state, _START)
                    ):
                        returning: i64 = 1
                        result: i64 = 0
                    else:
                        # Every caller up to the first frame would only pass
                        # this answer on.
                        store_i64(state, _PTR, ptr)
                        _settle(state)
                        return 1
                else:
                    store_i64(state, _PTR, ptr)
                    returning: i64 = 1
                    result: i64 = 1
            elif op == _MARK:
                mark: i64 = _word(code, pc)
                pc = pc + 1
                if mark & 1 != 0:
                    store_i64(state, _LASTINDEX, (mark >> 1) + 1)
                lastmark: i64 = load_i64(state, _LASTMARK)
                if mark > lastmark:
                    lastmark = lastmark + 1
                    while lastmark < mark:
                        store_i64(marks, lastmark * 8, -1)
                        lastmark = lastmark + 1
                    store_i64(state, _LASTMARK, mark)
                store_i64(marks, mark * 8, ptr)
            elif op == _REPEAT_ONE:
                least: i64 = _word(code, pc + 1)
                if least <= end - ptr:
                    count = _run_length(
                        text, width, end, code, pc + 3, ptr, _word(code, pc + 2)
                    )
                    if count >= least:
                        ptr = ptr + count
                        if (
                            _word(code, pc + _word(code, pc)) == _SUCCESS
                            and ptr == end
                            and (
                                top == 0
                                or load_i64(state, _ADVANCE) == 0
                                or ptr != load_i64(state, _START)
                            )
                        ):
                            # The tail is empty.
                            pc = pc + _word(code, pc)
                        else:
                            step: i64 = _S_REPEAT_ONE
                    else:
                        returning: i64 = 1
                        result: i64 = 0
                else:
                    returning: i64 = 1
                    result: i64 = 0
            elif op == _BRANCH:
                step: i64 = _S_BRANCH
            elif op == _MAX_UNTIL:
                repeat = load_ptr(state, _REPEAT_TOP)
                store_ptr(frame, _F_REPEAT, repeat)
                count = load_i64(repeat, _R_COUNT) + 1
                args: i64 = load_i64(repeat, _R_PC)
                most = _word(code, args + 2)
                store_i64(state, _PTR, ptr)
                if count < _word(code, args + 1):
                    store_i64(repeat, _R_COUNT, count)
                    call: i64 = _J_MAX_UNTIL_1
                    target = args + 3
                elif (count < most or most == _MAXREPEAT) and ptr != load_i64(
                    repeat, _R_LAST
                ):
                    # There may be enough items already, but more is better.
                    store_i64(repeat, _R_COUNT, count)
                    lastmark = load_i64(state, _LASTMARK)
                    store_i64(frame, _F_LASTMARK, lastmark)
                    store_i64(frame, _F_LASTINDEX, load_i64(state, _LASTINDEX))
                    if _marks_push(state, lastmark) != 0:
                        return _NO_MEMORY
                    # An item that takes no character must not repeat for ever.
                    store_i64(frame, _F_SAVED, load_i64(repeat, _R_LAST))
                    store_i64(repeat, _R_LAST, ptr)
                    call: i64 = _J_MAX_UNTIL_2
                    target = args + 3
                else:
                    store_ptr(state, _REPEAT_TOP, load_ptr(repeat, _R_PREVIOUS))
                    call: i64 = _J_MAX_UNTIL_3
                    target = pc
            elif op == _REPEAT:
                repeat = _repeat_open(state, pc)
                if ptr_is_null(repeat) != 0:
                    return _NO_MEMORY
                store_ptr(frame, _F_REPEAT, repeat)
                call: i64 = _J_REPEAT
                target = pc + _word(code, pc)
            elif op == _AT:
                if _at(text, width, end, ptr, _word(code, pc)) != 0:
                    pc = pc + 1
                else:
                    returning: i64 = 1
                    result: i64 = 0
            elif op == _JUMP:
                pc = pc + _word(code, pc)
            elif op == _ANY:
                if ptr < end and _char(text, width, ptr) != 10:
                    ptr = ptr + 1
                else:
                    returning: i64 = 1
                    result: i64 = 0
            elif op == _ANY_ALL:
                if ptr < end:
                    ptr = ptr + 1
                else:
                    returning: i64 = 1
                    result: i64 = 0
            elif op == _NOT_LITERAL or op == _CATEGORY:
                if ptr < end and _one(code, pc - 1, _char(text, width, ptr)) != 0:
                    pc = pc + 1
                    ptr = ptr + 1
                else:
                    returning: i64 = 1
                    result: i64 = 0
            elif op == _MIN_UNTIL:
                repeat = load_ptr(state, _REPEAT_TOP)
                store_ptr(frame, _F_REPEAT, repeat)
                count = load_i64(repeat, _R_COUNT) + 1
                args = load_i64(repeat, _R_PC)
                store_i64(state, _PTR, ptr)
                if count < _word(code, args + 1):
                    store_i64(repeat, _R_COUNT, count)
                    call: i64 = _J_MIN_UNTIL_1
                    target = args + 3
                else:
                    previous = load_ptr(repeat, _R_PREVIOUS)
                    store_ptr(state, _REPEAT_TOP, previous)
                    lastmark = load_i64(state, _LASTMARK)
                    store_i64(frame, _F_LASTMARK, lastmark)
                    store_i64(frame, _F_LASTINDEX, load_i64(state, _LASTINDEX))
                    if ptr_is_null(previous) == 0:
                        if _marks_push(state, lastmark) != 0:
                            return _NO_MEMORY
                    call: i64 = _J_MIN_UNTIL_2
                    target = pc
            elif op == _MIN_REPEAT_ONE:
                least = _word(code, pc + 1)
                if least <= end - ptr:
                    if least > 0:
                        count = _run_length(text, width, end, code, pc + 3, ptr, least)
                    if count >= least:
                        ptr = ptr + count
                        step: i64 = _S_MIN_REPEAT_ONE
                    else:
                        returning: i64 = 1
                        result: i64 = 0
                else:
                    returning: i64 = 1
                    result: i64 = 0
            elif op == _ASSERT:
                back: i64 = _word(code, pc + 1)
                if ptr >= back:
                    store_i64(state, _PTR, ptr - back)
                    call: i64 = _J_ASSERT
                    target = pc + 2
                else:
                    returning: i64 = 1
                    result: i64 = 0
            elif op == _ASSERT_NOT:
                back = _word(code, pc + 1)
                if ptr >= back:
                    store_i64(state, _PTR, ptr - back)
                    lastmark = load_i64(state, _LASTMARK)
                    store_i64(frame, _F_LASTMARK, lastmark)
                    store_i64(frame, _F_LASTINDEX, load_i64(state, _LASTINDEX))
                    if ptr_is_null(load_ptr(state, _REPEAT_TOP)) == 0:
                        if _marks_push(state, lastmark) != 0:
                            return _NO_MEMORY
                    call: i64 = _J_ASSERT_NOT
                    target = pc + 2
                else:
                    pc = pc + _word(code, pc)
            elif op == _GROUPREF or (
                op == _GROUPREF_IGNORE
                or op == _GROUPREF_UNI_IGNORE
                or op == _GROUPREF_LOC_IGNORE
            ):
                group: i64 = _word(code, pc) * 2
                found: i64 = -1
                if group < load_i64(state, _LASTMARK):
                    low: i64 = load_i64(marks, group * 8)
                    high: i64 = load_i64(marks, group * 8 + 8)
                    if low >= 0 and high >= low:
                        found = _same_group(text, width, end, ptr, low, high, op)
                if found >= 0:
                    ptr = found
                    pc = pc + 1
                else:
                    returning: i64 = 1
                    result: i64 = 0
            elif op == _GROUPREF_EXISTS:
                group = _word(code, pc) * 2
                found: i64 = 0
                if group < load_i64(state, _LASTMARK):
                    low = load_i64(marks, group * 8)
                    high = load_i64(marks, group * 8 + 8)
                    if low >= 0 and high >= low:
                        found: i64 = 1
                if found != 0:
                    pc = pc + 2
                else:
                    pc = pc + _word(code, pc + 1)
            elif op == _ATOMIC_GROUP:
                call: i64 = _J_ATOMIC
                target = pc + 1
            elif op == _POSSESSIVE_REPEAT_ONE:
                least = _word(code, pc + 1)
                returning: i64 = 1
                result: i64 = 0
                if least <= end - ptr:
                    count = _run_length(
                        text, width, end, code, pc + 3, ptr, _word(code, pc + 2)
                    )
                    if count >= least:
                        ptr = ptr + count
                        pc = pc + _word(code, pc)
                        returning: i64 = 0
            elif op == _POSSESSIVE_REPEAT:
                # The items see a repeat of their own, so that they save marks.
                repeat = _repeat_open(state, pc)
                if ptr_is_null(repeat) != 0:
                    return _NO_MEMORY
                store_ptr(frame, _F_REPEAT, repeat)
                store_i64(frame, _F_SAVED, -1)
                store_i64(state, _PTR, ptr)
                step: i64 = _S_POSSESSIVE
            elif op == _INFO:
                if end - ptr < _word(code, pc + 2):
                    returning: i64 = 1
                    result: i64 = 0
                else:
                    pc = pc + _word(code, pc)
            elif op == _FAILURE:
                returning: i64 = 1
                result: i64 = 0
            else:
                # Every other opcode takes one character.
                if ptr < end and _one(code, pc - 1, _char(text, width, ptr)) != 0:
                    if (
                        op == _IN_IGNORE
                        or op == _IN_UNI_IGNORE
                        or op == _IN_LOC_IGNORE
                    ):
                        pc = pc + _word(code, pc)
                    else:
                        pc = pc + 1
                    ptr = ptr + 1
                else:
                    returning: i64 = 1
                    result: i64 = 0
            if step != _S_NONE and step != _S_POSSESSIVE:
                lastmark = load_i64(state, _LASTMARK)
                store_i64(frame, _F_LASTMARK, lastmark)
                store_i64(frame, _F_LASTINDEX, load_i64(state, _LASTINDEX))
                if ptr_is_null(load_ptr(state, _REPEAT_TOP)) == 0:
                    if _marks_push(state, lastmark) != 0:
                        return _NO_MEMORY
        if step == _S_REPEAT_ONE:
            least = _word(code, pc + 1)
            target = pc + _word(code, pc)
            if _word(code, target) == _LITERAL:
                # Only where the literal stands can the tail match.
                literal: i64 = _word(code, target + 1)
                while count >= least and (
                    ptr >= end or _char(text, width, ptr) != literal
                ):
                    ptr = ptr - 1
                    count = count - 1
            if count >= least:
                call: i64 = _J_REPEAT_ONE
            else:
                returning: i64 = 1
        elif step == _S_BRANCH:
            while True:
                skip: i64 = _word(code, pc)
                if skip == 0:
                    returning: i64 = 1
                    break
                first: i64 = _word(code, pc + 1)
                if first == _LITERAL:
                    if ptr < end and _char(text, width, ptr) == _word(code, pc + 2):
                        break
                elif first == _IN:
                    if ptr < end and (
                        _charset(code, pc + 3, _char(text, width, ptr)) != 0
                    ):
                        break
                else:
                    break
                pc = pc + skip
            if returning == 0:
                call: i64 = _J_BRANCH
                target = pc + 1
        elif step == _S_MIN_REPEAT_ONE:
            most = _word(code, pc + 2)
            if most == _MAXREPEAT or count <= most:
                call: i64 = _J_MIN_REPEAT_ONE
                target = pc + _word(code, pc)
            else:
                returning: i64 = 1
        elif step == _S_POSSESSIVE:
            most = _word(code, pc + 2)
            ptr = load_i64(state, _PTR)
            if count < _word(code, pc + 1):
                call: i64 = _J_POSSESSIVE_1
                target = pc + 3
            elif (count < most or most == _MAXREPEAT) and ptr != load_i64(
                frame, _F_SAVED
            ):
                lastmark = load_i64(state, _LASTMARK)
                store_i64(frame, _F_LASTMARK, lastmark)
                store_i64(frame, _F_LASTINDEX, load_i64(state, _LASTINDEX))
                if _marks_push(state, lastmark) != 0:
                    return _NO_MEMORY
                store_i64(frame, _F_SAVED, ptr)
                call: i64 = _J_POSSESSIVE_2
                target = pc + 3
            else:
                # The tail follows the SUCCESS that ends the item.
                _repeat_close(state, load_ptr(frame, _F_REPEAT))
                pc = pc + _word(code, pc) + 1
        if returning != 0 and step != _S_NONE:
            # The last way through this frame failed.
            result: i64 = 0
            if ptr_is_null(load_ptr(state, _REPEAT_TOP)) == 0:
                _marks_drop(state, load_i64(frame, _F_LASTMARK))
        if call != 0:
            if call != _J_ASSERT and call != _J_ASSERT_NOT:
                if call != _J_POSSESSIVE_1 and call != _J_POSSESSIVE_2:
                    store_i64(state, _PTR, ptr)
            else:
                top: i64 = 0
            if call == _J_ATOMIC or call == _J_POSSESSIVE_1 or call == _J_POSSESSIVE_2:
                top: i64 = 0
            store_i64(frame, _F_PTR, ptr)
            store_i64(frame, _F_PC, pc)
            store_i64(frame, _F_COUNT, count)
            offset = offset + _FRAME_BYTES
            if _grow(state, _FRAMES, _FRAMES_BYTES, offset + _FRAME_BYTES) != 0:
                return _NO_MEMORY
            frame = ptr_add(load_ptr(state, _FRAMES), offset)
            store_i64(frame, _F_JUMP, call)
            store_i64(frame, _F_TOP, top)
            ptr = load_i64(state, _PTR)
            pc = target


@c_abi_export("pcc_sre_core_forget_groups")
def _forget_groups(state) -> None:
    store_i64(state, _LASTMARK, -1)
    store_i64(state, _LASTINDEX, -1)


@c_abi_export("pcc_sre_core_match_at")
def _match_at(state, code, pc: i64, start: i64, ptr: i64) -> i64:
    _forget_groups(state)
    store_i64(state, _START, start)
    store_i64(state, _PTR, ptr)
    return _match(state, code, pc)


@c_abi_export("pcc_sre_core_search")
def _search(state, code) -> i64:
    """Find the first match from the state's start on."""
    text = load_ptr(state, _TEXT)
    width: i64 = load_i64(state, _WIDTH)
    end: i64 = load_i64(state, _END)
    ptr: i64 = load_i64(state, _START)
    pc: i64 = 0
    flags: i64 = 0
    last: i64 = end
    if ptr > end:
        return 0
    if _word(code, 0) == _INFO:
        flags = _word(code, 2)
        least: i64 = _word(code, 3)
        if end - ptr < least:
            return 0
        if least > 1:
            last = end - (least - 1)
        pc = 1 + _word(code, 1)
    status: i64 = 0
    if flags & _INFO_PREFIX != 0:
        # <length> <skip> <prefix> <overlap>. The overlap says how much of the
        # prefix still stands after a mismatch.
        length: i64 = _word(code, 5)
        skip: i64 = _word(code, 6)
        overlap: i64 = 7 + length - 1
        first: i64 = _word(code, 7)
        store_i64(state, _ADVANCE, 0)
        held: i64 = 0
        while ptr < end:
            ch: i64 = _char(text, width, ptr)
            if held == 0 and ch != first:
                ptr = ptr + 1
                continue
            while held > 0 and ch != _word(code, 7 + held):
                held = _word(code, overlap + held)
            if ch == _word(code, 7 + held):
                held = held + 1
            ptr = ptr + 1
            if held == length:
                start: i64 = ptr - length
                if flags & _INFO_LITERAL != 0:
                    _forget_groups(state)
                    store_i64(state, _START, start)
                    store_i64(state, _PTR, ptr)
                    return 1
                status = _match_at(state, code, pc + 2 * skip, start, start + skip)
                if status != 0:
                    return status
                held = _word(code, overlap + held)
        return 0
    if flags & _INFO_CHARSET != 0:
        store_i64(state, _ADVANCE, 0)
        while ptr < end:
            if _charset(code, 5, _char(text, width, ptr)) != 0:
                status = _match_at(state, code, pc, ptr, ptr)
                if status != 0:
                    return status
            ptr = ptr + 1
        return 0
    status = _match_at(state, code, pc, ptr, ptr)
    if status != 0:
        return status
    store_i64(state, _ADVANCE, 0)
    if _word(code, pc) == _AT:
        where: i64 = _word(code, pc + 1)
        if where == 0 or where == 2:
            return 0
    while ptr < last:
        ptr = ptr + 1
        status = _match_at(state, code, pc, ptr, ptr)
        if status != 0:
            return status
    return 0


@c_abi_export("pcc_sre_core_open")
def _open(state, text, width: i64, start: i64, end: i64, groups: i64) -> i64:
    """Set up the state of one subject."""
    store_ptr(state, _TEXT, text)
    store_i64(state, _WIDTH, width)
    store_i64(state, _END, end)
    store_i64(state, _START, start)
    store_i64(state, _PTR, start)
    store_i64(state, _LASTMARK, -1)
    store_i64(state, _LASTINDEX, -1)
    store_ptr(state, _REPEAT_TOP, null())
    store_i64(state, _FULL, 0)
    store_i64(state, _ADVANCE, 0)
    store_ptr(state, _FRAMES, null())
    store_i64(state, _FRAMES_BYTES, 0)
    store_ptr(state, _DATA, null())
    store_i64(state, _DATA_BYTES, 0)
    store_i64(state, _DATA_TOP, 0)
    store_ptr(state, _REPEATS_FREE, null())
    store_ptr(state, _REPEATS_ALL, null())
    marks = malloc(groups * 16 + 16)
    store_ptr(state, _MARKS, marks)
    if ptr_is_null(marks) != 0:
        return -1
    return 0


@c_abi_export("pcc_sre_core_close")
def _close(state) -> None:
    free(load_ptr(state, _MARKS))
    free(load_ptr(state, _FRAMES))
    free(load_ptr(state, _DATA))
    repeat = load_ptr(state, _REPEATS_ALL)
    while ptr_is_null(repeat) == 0:
        following = load_ptr(repeat, _R_ALL)
        free(repeat)
        repeat = following


@c_abi_export("pcc_sre_core_spans_put")
def _spans_put(state, spans, at: i64, groups: i64) -> None:
    """Write one match: the last closed group, then a start and end per group."""
    store_i64(spans, at * 8, load_i64(state, _LASTINDEX))
    store_i64(spans, at * 8 + 8, load_i64(state, _START))
    store_i64(spans, at * 8 + 16, load_i64(state, _PTR))
    marks = load_ptr(state, _MARKS)
    lastmark: i64 = load_i64(state, _LASTMARK)
    group: i64 = 0
    while group < groups:
        low: i64 = -1
        high: i64 = -1
        if group * 2 + 1 <= lastmark:
            low = load_i64(marks, group * 16)
            high = load_i64(marks, group * 16 + 8)
            if low < 0 or high < 0:
                low: i64 = -1
                high: i64 = -1
        at = at + 2
        store_i64(spans, at * 8 + 8, low)
        store_i64(spans, at * 8 + 16, high)
        group = group + 1


@c_abi_export("pcc_sre_find")
def pcc_sre_find(
    code, text, width: i64, start: i64, end: i64, groups: i64, mode: i64, advance: i64, spans
) -> i64:
    """Find one match and write it to ``spans`` (``groups * 2 + 3`` words).

    ``mode`` is 0 for a match at ``start``, 1 for a match of all characters up
    to ``end``, and 2 for the first match. With ``advance`` the match must not
    be empty at ``start``. The answer is 1, 0 for no match, or negative when
    there is no memory.
    """
    state = stack_alloc(_STATE_BYTES)
    if _open(state, text, width, start, end, groups) != 0:
        return _NO_MEMORY
    store_i64(state, _ADVANCE, advance)
    status: i64 = 0
    if mode == 2:
        status = _search(state, code)
    else:
        store_i64(state, _FULL, mode)
        status = _match_at(state, code, 0, start, start)
    if status > 0:
        _spans_put(state, spans, 0, groups)
    _close(state)
    return status


@c_abi_export("pcc_sre_find_all")
def pcc_sre_find_all(
    code, text, width: i64, start: i64, end: i64, groups: i64, most: i64, output
) -> i64:
    """Find the matches that follow each other, at most ``most`` unless it is 0.

    ``output`` gets a block of the matches, each as ``pcc_sre_find`` writes
    it; the caller frees the block. The answer is the number of words in it,
    or negative when there is no memory. An empty match may follow a match,
    but not an empty one at the same place.
    """
    store_ptr(output, 0, null())
    state = stack_alloc(_STATE_BYTES)
    if _open(state, text, width, start, end, groups) != 0:
        return _NO_MEMORY
    size: i64 = groups * 2 + 3
    used: i64 = 0
    room: i64 = 0
    found: i64 = 0
    while (most == 0 or found < most) and load_i64(state, _START) <= end:
        status: i64 = _search(state, code)
        if status == 0:
            break
        if status > 0 and used + size > room:
            room = room * 2
            if room < size * 8:
                room = size * 8
            larger = realloc(load_ptr(output, 0), room * 8)
            if ptr_is_null(larger) != 0:
                status: i64 = _NO_MEMORY
            else:
                store_ptr(output, 0, larger)
        if status < 0:
            free(load_ptr(output, 0))
            store_ptr(output, 0, null())
            used: i64 = _NO_MEMORY
            break
        _spans_put(state, load_ptr(output, 0), used, groups)
        used = used + size
        found = found + 1
        finish: i64 = load_i64(state, _PTR)
        if finish == load_i64(state, _START):
            store_i64(state, _ADVANCE, 1)
        else:
            store_i64(state, _ADVANCE, 0)
        store_i64(state, _START, finish)
    _close(state)
    return used
