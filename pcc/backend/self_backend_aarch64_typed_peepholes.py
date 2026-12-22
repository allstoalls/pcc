"""Exact producer-provenance counterparts of the first fourteen ARM peepholes.

The input is the complete ordered module event stream. Words are never decoded
for matcher eligibility. Selected register-field edits have per-form provenance
proofs; all other new instructions use the canonical typed encoders.
"""
from __future__ import annotations

import sys

from pcc import i64
from pcc.unsafe import int_to_ptr, load_i64

from . import self_backend_aarch64_semantics as sem
from .arm64_encode import (
    EMITTED_INSTRUCTION_MOVE, EMITTED_INSTRUCTION_SCALAR, EMITTED_INSTRUCTION_UNSCALED,
    encode_emitted_load_store_parts,
    STRUCTURED_FIXUP_BRANCH19, STRUCTURED_FIXUP_BRANCH26,
    encode_emitted_move_register_parts, encode_emitted_compare_register_parts,
    encode_emitted_addsub_register_parts, EncodeError,
    encode_emitted_compare_immediate_parts, encode_emitted_branch_base_parts,
)
from .arm64_encode_producer import encode_producer_registers, encode_producer_immediate
from .self_backend_aarch64_fragments import (
    AArch64EmissionFragments, EMISSION_RECORD_LABEL,
    EMISSION_RECORD_MEMORY_PAIR_BARRIER, EMISSION_RECORD_EMPTY,
    EMISSION_RECORD_DIRECTIVE,
)
from .self_backend_value_arena import CompilerInt2, CompilerInt4, CompilerIntArena, CompilerRecordSpanArena
from .self_backend_aarch64_typed_pass_context import _exact_host_headers
from .self_backend_aarch64_window_mask import NecessaryWindowMask, ZERO_TEST, CSET_BRANCH, SIGN_LOAD, TLV_CALL

_RENAMEABLE = frozenset((
    "add", "adds", "sub", "subs", "adrp", "orr", "orn", "and", "ands",
    "eor", "eon", "bic", "mul", "madd", "msub", "smulh", "umulh", "sdiv",
    "udiv", "lsl", "lsr", "asr", "ror", "lslv", "lsrv", "asrv", "neg",
    "negs", "mvn", "sxtw", "sxth", "sxtb", "uxtb", "uxth", "ubfx", "sbfx",
    "ubfiz", "sbfiz", "csel", "csinc", "csinv", "csneg", "cset", "csetm",
    "cinc", "ldr", "ldur", "ldrb", "ldurb", "ldrh", "ldurh", "ldrsw",
    "ldursw", "ldrsb", "ldursb", "ldrsh", "ldursh", "mov", "movz", "movn",
    "fmov", "fcvtzs", "fcvtzu", "clz",
))
_NO_DEFINE = frozenset((
    "cmp", "cmn", "tst", "fcmp", "ret", "br", "blr", "tbz", "tbnz",
    "stur", "str", "stlr", "sturb", "strb", "stlrb", "sturh", "strh",
    "stlrh", "stp", "b", "bl", "cbz", "cbnz",
))
_INVERSE = {"eq":"ne", "ne":"eq", "lt":"ge", "le":"gt", "gt":"le",
            "ge":"lt", "lo":"hs", "ls":"hi", "hi":"ls", "hs":"lo",
            "mi":"pl", "pl":"mi", "vs":"vc", "vc":"vs"}


def _reg(value: int) -> CompilerInt4:
    return CompilerInt4(sem.TOKEN_REGISTER, value, 0, 0)


def _spelling(value: int) -> str:
    return sem.semantic_register_spelling(value)


def _class(value: int) -> str:
    return _spelling(value)[0] if value >= 0 else ""


def _scratch(value: int) -> bool:
    return 9 <= value <= 15 or 41 <= value <= 47


def _number(value: int) -> int:
    if value in (sem.REGISTER_XZR, sem.REGISTER_WZR, sem.REGISTER_SP, sem.REGISTER_WSP):
        return 31
    if value == sem.REGISTER_FP:
        return 29
    if value == sem.REGISTER_LR:
        return 30
    return value & 31


def _alias(value: int) -> int:
    if 0 <= value <= 30:
        return value + 32
    if 32 <= value <= 62:
        return value - 32
    return value


def _forward_alias(value: int) -> str:
    spelling = _spelling(value)
    if spelling[0] in ("w", "x"):
        return "gpr:" + spelling[1:]
    if spelling[0] in ("s", "d"):
        return "fp:" + spelling[1:]
    return spelling


def _same(a: CompilerInt4, b: CompilerInt4) -> bool:
    return (a.first == b.first and a.second == b.second
            and a.third == b.third and a.fourth == b.fourth)


# Candidate search on the CPython host. Every window a pass can rewrite
# starts with one of a few opcodes, and most records start none, yet each
# pass used to test every position in Python. _host_positions finds the
# positions whose record has one of the given header opcodes with C-level
# bytes and regular-expression scans (an instruction's header carries its
# opcode; a label or directive's is zero), and the passes bulk-copy the IDs
# between those positions. The result is a superset of the positions a pass
# can rewrite, so the output is unchanged. Native arenas (pcc1) and opcodes
# at or above 254 keep the record-by-record scan.
_HOST_OPCODE_BYTES = bytes([value if value < 254 else 255 for value in range(1024)])
_HOST_PATTERNS: dict = {}


def _host_positions(p, opcodes: tuple):
    """Sorted positions of P.ids whose header opcode is in OPCODES, or None."""
    if sys.implementation.name == "cpython":
        from .self_backend_aarch64_host_flat_sequence import flat_positions
        flat = flat_positions(p, opcodes)
        if flat is not None:
            return flat
    fragments = p.fragments
    semantics = p.semantics
    if (p.ids._address != 0 or fragments.records._address != 0
            or semantics.headers._address != 0 or type(p.ids._values) is not list):
        return None
    for opcode in opcodes:
        # Zero selects the records without an instruction header.
        if type(opcode) is not int or opcode < 0 or opcode >= 254:
            return None
    headers = semantics.headers._values
    total = semantics.headers._length // 4
    codes = getattr(fragments, "decoded_opcode_codes", None)
    try:
        if semantics is fragments.semantics and type(codes) is bytearray:
            # Records and headers are append-only while a module is emitted.
            if len(codes) < total:
                codes.extend(map(_HOST_OPCODE_BYTES.__getitem__, headers[len(codes) * 4:total * 4:4]))
        else:
            codes = bytes(map(_HOST_OPCODE_BYTES.__getitem__, headers[0:total * 4:4]))
        sequence = bytes(map(codes.__getitem__, p.ids._values))
        summary = p.window_mask
        if summary is not None and not summary.ready:
            summary.observe_host_initial(sequence)
    except IndexError:
        return None
    pattern = _HOST_PATTERNS.get(opcodes)
    if pattern is None:
        import re
        pattern = re.compile(b"[" + b"".join(re.escape(bytes((opcode,))) for opcode in opcodes) + b"]")
        _HOST_PATTERNS[opcodes] = pattern
    return [match.start() for match in pattern.finditer(sequence)]


def _host_copy_to_candidate(p, positions, cursor: int, index: int, copy: bool):
    """Bulk-copy P.ids from INDEX to the next candidate; return (cursor, index).

    INDEX is unchanged when it is itself a candidate. COPY false only skips
    (the deferred-prefix stack pass replays the prefix at its first rewrite).
    """
    while cursor < len(positions) and positions[cursor] < index:
        cursor += 1
    stop = positions[cursor] if cursor < len(positions) else p.ids._length
    if stop > index and copy:
        p.output.extend_from(p.ids, index, stop - index)
    return cursor, max(stop, index)


# Necessary producer-header predicates only. These opcodes are the same
# validated semantic IDs used by the exact ordinary matchers; encoded words
# are never decoded or used to establish eligibility.
_NATIVE_STUR = sem.semantic_opcode_id("stur")
_NATIVE_LDUR = sem.semantic_opcode_id("ldur")
_NATIVE_STURB = sem.semantic_opcode_id("sturb")
_NATIVE_LDURB = sem.semantic_opcode_id("ldurb")
_NATIVE_STR = sem.semantic_opcode_id("str")
_NATIVE_STRB = sem.semantic_opcode_id("strb")
_NATIVE_MOVZ = sem.semantic_opcode_id("movz")
_NATIVE_MOV = sem.semantic_opcode_id("mov")
_NATIVE_CMP = sem.semantic_opcode_id("cmp")
_NATIVE_ADD = sem.semantic_opcode_id("add")
_NATIVE_SUB = sem.semantic_opcode_id("sub")
_NATIVE_CSET = sem.semantic_opcode_id("cset")
_NATIVE_AND = sem.semantic_opcode_id("and")
_NATIVE_CBZ = sem.semantic_opcode_id("cbz")
_NATIVE_CBNZ = sem.semantic_opcode_id("cbnz")
_NATIVE_FCMP = sem.semantic_opcode_id("fcmp")
_NATIVE_LDR = sem.semantic_opcode_id("ldr")
_NATIVE_SXTW = sem.semantic_opcode_id("sxtw")
_NATIVE_ADRP = sem.semantic_opcode_id("adrp")
_NATIVE_BLR = sem.semantic_opcode_id("blr")
_NATIVE_OPCODE_LIMIT = len(sem.OPCODE_NAMES)
_NATIVE_FORM_CANONICAL = sem.FORM_CANONICAL


def _native_initial_window_ready(fragments, semantics, ids, mask: NecessaryWindowMask,
                                 record_count: int) -> bool:
    # Complete producer validation happens before the first pass. Restrict
    # scalar replay to the same exact append-only owner and an unobserved
    # private mask. Public/debug/custom phase observers keep the dense path.
    return (type(mask) is NecessaryWindowMask and mask.valid and not mask.ready
            and not mask.dirty and mask.possible == 0
            and mask.prior1 == -1 and mask.prior2 == -1 and mask.prior3 == -1
            and type(fragments) is AArch64EmissionFragments
            and semantics is fragments.semantics
            and type(semantics) is sem.AArch64InstructionSemantics
            and not semantics.closed and not semantics.verify_each
            and semantics.complete_records == record_count
            and semantics.complete_symbols == len(fragments.symbol_names)
            and type(ids) is CompilerIntArena and ids._address != 0
            and type(fragments.records) is CompilerIntArena
            and type(semantics.headers) is CompilerIntArena
            and type(semantics.tokens) is CompilerIntArena)


def _native_initial_window_state(ids: CompilerIntArena, records: CompilerIntArena,
                                  headers: CompilerIntArena, tokens: CompilerIntArena) -> CompilerInt4:
    """Transactional scalar validation and the exact initial window summary.

    No mask object is touched. A denied scan returns a negative first field;
    the original validation loop then runs from its original position with
    its exact errors and revocation order. The complete-owner proof still
    covers token content/symbol validation; these are precisely the live ID
    and require_header form/span checks repeated by the first _Pass with
    verify_each disabled. Raw addresses never escape or outlive this scan.
    """
    n: int = ids._length
    record_words: int = records._length
    header_words: int = headers._length
    token_words: int = tokens._length
    if (n < 0 or n > ids._capacity or n > 0x0FFFFFFFFFFFFFFF
            or record_words < 0 or record_words > records._capacity
            or record_words > 0x0FFFFFFFFFFFFFFF or record_words % 4
            or header_words != record_words or header_words > headers._capacity
            or token_words < 0 or token_words > tokens._capacity or token_words % 4
            or ids._closed or records._closed or headers._closed or tokens._closed
            or ids._address == 0 or records._address == 0 or headers._address == 0):
        return CompilerInt4(-1, -1, -1, -1)
    count: int = record_words // 4
    token_count: int = token_words // 4
    id_base = int_to_ptr(ids._address)
    record_base = int_to_ptr(records._address)
    header_base = int_to_ptr(headers._address)
    possible: int = 0
    a: int = -1
    b: int = -1
    c: int = -1
    index: int = 0
    while index < n:
        rid: int = load_i64(id_base, index * 8)
        if rid < 0 or rid >= count:
            return CompilerInt4(-1, -1, -1, -1)
        offset: int = rid * 32
        family: int = load_i64(record_base, offset + 8)
        code: int = 0
        if family >= 0:
            code = load_i64(header_base, offset)
            form: int = load_i64(header_base, offset + 8)
            first: int = load_i64(header_base, offset + 16)
            length: int = load_i64(header_base, offset + 24)
            if (code <= 0 or code >= _NATIVE_OPCODE_LIMIT or form != _NATIVE_FORM_CANONICAL
                    or first < 0 or first > token_count
                    or length < 0 or length > token_count - first):
                return CompilerInt4(-1, -1, -1, -1)
        elif (family != EMISSION_RECORD_LABEL and family != EMISSION_RECORD_EMPTY
                and family != EMISSION_RECORD_DIRECTIVE and family != EMISSION_RECORD_MEMORY_PAIR_BARRIER):
            # The original loop owns this revocation (and any later error).
            return CompilerInt4(-1, -1, -1, -1)
        else:
            # require_complete certified empty event provenance. Deny raw
            # authority if that certificate and the columns disagree.
            if (load_i64(header_base, offset) != 0
                    or load_i64(header_base, offset + 8) != 0
                    or load_i64(header_base, offset + 16) != 0
                    or load_i64(header_base, offset + 24) != 0):
                return CompilerInt4(-1, -1, -1, -1)
        # Exact NecessaryWindowMask.observe semantics, but scalar locals and
        # one aggregate publication instead of a managed call per record.
        if code == _NATIVE_CBZ or code == _NATIVE_CBNZ:
            if a == _NATIVE_MOVZ:
                possible |= ZERO_TEST
            if a == _NATIVE_STURB and b == _NATIVE_CSET and (c == _NATIVE_CMP or c == _NATIVE_FCMP):
                possible |= CSET_BRANCH
        elif code == _NATIVE_SXTW and (a == _NATIVE_LDR or a == _NATIVE_LDUR):
            possible |= SIGN_LOAD
        elif code == _NATIVE_BLR and a == _NATIVE_LDR and b == _NATIVE_ADD and c == _NATIVE_ADRP:
            possible |= TLV_CALL
        c = b
        b = a
        a = code
        index += 1
    return CompilerInt4(possible, a, b, c)


def _native_sparse_window_ready(p, mode: int, retained_start: int) -> bool:
    # This authority is not the CPython owned-timer/owner-transfer guard.
    # The private module-sink window summary has survived stable producer
    # observation and this _Pass's complete live validation. A public call,
    # verification-each run, custom observer, lost proof or host projection
    # retains the ordinary matcher and all its reads.
    mask = p.window_mask
    return (((mode in (1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12) and retained_start >= 0)
             or (mode == 9 and retained_start == -1))
            and mask is not None and mask.valid and mask.ready
            and type(p.fragments) is AArch64EmissionFragments
            and p.semantics is p.fragments.semantics
            and type(p.semantics) is sem.AArch64InstructionSemantics
            and not p.semantics.verify_each
            and type(p.ids) is CompilerIntArena
            and type(p.semantics.headers) is CompilerIntArena
            and p.ids._address != 0 and p.semantics.headers._address != 0)


def _native_next_peephole_candidate(ids: CompilerIntArena, headers: CompilerIntArena,
                                     start: int, mode: int) -> int:
    """First possible exact matcher start, len(ids), or -1 to fall back.

    The caller owns a flat private scratch copy of live record IDs. Headers
    are the append-only semantic owner for those IDs. Both raw addresses are
    borrowed only for this bounded read-only scalar scan; neither arena grows,
    closes, escapes, or stores a raw pointer here. The next scan reacquires
    addresses after a matcher may append new provenance. The scalar bounds
    check precedes every header load; a denied scan resumes the original
    matcher at the original requested start.

    After the bounds check every scanned value is a 64-bit arena word or an
    index below the arena length, so the loop uses machine integers.
    """
    n: int = ids._length
    header_words: int = headers._length
    if ((mode != 1 and mode != 2 and mode != 3 and mode != 4 and mode != 5
         and mode != 6 and mode != 7 and mode != 8 and mode != 10
         and mode != 11 and mode != 12) or start < 0 or start > n
            or n < 0 or n > ids._capacity or header_words < 0
            or header_words > headers._capacity or header_words % 4
            or ids._closed or headers._closed
            or ids._address == 0 or headers._address == 0):
        return -1
    count: i64 = i64(header_words // 4)
    id_base = int_to_ptr(ids._address)
    header_base = int_to_ptr(headers._address)
    width: int = 4 if mode == 12 else (3 if mode == 2 else 2)
    stop: i64 = i64(n - width + 1)
    op_add: i64 = i64(_NATIVE_ADD)
    op_and: i64 = i64(_NATIVE_AND)
    op_cbnz: i64 = i64(_NATIVE_CBNZ)
    op_cbz: i64 = i64(_NATIVE_CBZ)
    op_cmp: i64 = i64(_NATIVE_CMP)
    op_cset: i64 = i64(_NATIVE_CSET)
    op_ldur: i64 = i64(_NATIVE_LDUR)
    op_ldurb: i64 = i64(_NATIVE_LDURB)
    op_mov: i64 = i64(_NATIVE_MOV)
    op_movz: i64 = i64(_NATIVE_MOVZ)
    op_str: i64 = i64(_NATIVE_STR)
    op_strb: i64 = i64(_NATIVE_STRB)
    op_stur: i64 = i64(_NATIVE_STUR)
    op_sturb: i64 = i64(_NATIVE_STURB)
    op_sub: i64 = i64(_NATIVE_SUB)
    # A scan has one fixed mode. Resolve its leading opcode once, before
    # visiting the live IDs. Only the two stack modes admit a second lead.
    lead: i64 = op_mov
    stack: bool = mode == 1 or mode == 2
    if stack:
        lead = op_stur
    elif mode == 3 or mode == 5 or mode == 11:
        lead = op_movz
    elif mode == 12:
        lead = op_cset
    selected: i64 = i64(mode)
    index: i64 = i64(start)
    while index < stop:
        a: i64 = i64(load_i64(id_base, index * 8))
        if a < 0 or a >= count:
            return -1
        first: i64 = i64(load_i64(header_base, a * 32))
        if first == lead or (stack and first == op_sturb):
            b: i64 = i64(load_i64(id_base, (index + 1) * 8))
            if b < 0 or b >= count:
                return -1
            second: i64 = i64(load_i64(header_base, b * 32))
            if selected == 1:
                if ((first == op_stur and second == op_ldur)
                        or (first == op_sturb and second == op_ldurb)):
                    return int(index)
            elif selected == 3 or selected == 4:
                if (second == op_stur or second == op_str
                        or second == op_sturb or second == op_strb):
                    return int(index)
            elif (selected == 5 or selected == 6) and second == op_cmp:
                return int(index)
            elif (selected == 7 or selected == 11) and (second == op_cbz or second == op_cbnz):
                return int(index)
            elif selected == 8 and (second == op_add or second == op_sub):
                return int(index)
            elif selected == 10 and second == op_mov:
                return int(index)
            elif selected == 2 and (second == op_ldur or second == op_ldurb):
                c: i64 = i64(load_i64(id_base, (index + 2) * 8))
                if c < 0 or c >= count:
                    return -1
                third: i64 = i64(load_i64(header_base, c * 32))
                if ((first == op_stur and third == op_ldur)
                        or (first == op_sturb and third == op_ldurb)):
                    return int(index)
            elif selected == 12 and second == op_sturb:
                c: i64 = i64(load_i64(id_base, (index + 2) * 8))
                if c < 0 or c >= count:
                    return -1
                third: i64 = i64(load_i64(header_base, c * 32))
                if third == op_and:
                    d: i64 = i64(load_i64(id_base, (index + 3) * 8))
                    if d < 0 or d >= count:
                        return -1
                    fourth: i64 = i64(load_i64(header_base, d * 32))
                    if fourth == op_cbz or fourth == op_cbnz:
                        return int(index)
        index += 1
    return n


def _native_next_scratch_move(ids: CompilerIntArena, headers: CompilerIntArena,
                              start: int) -> int:
    # Mode9 sees previous selected output, so only the current MOV opcode
    # is a necessary predicate. Keep this separate from the other native
    # window scanner: their bounds and predicate costs remain unchanged.
    n: int = ids._length
    header_words: int = headers._length
    if (start < 0 or start > n or n < 0 or n > ids._capacity
            or header_words < 0 or header_words > headers._capacity
            or header_words % 4 or ids._closed or headers._closed
            or ids._address == 0 or headers._address == 0):
        return -1
    count: int = header_words // 4
    id_base = int_to_ptr(ids._address)
    header_base = int_to_ptr(headers._address)
    index: int = start
    while index < n:
        rid: int = load_i64(id_base, index * 8)
        if rid < 0 or rid >= count:
            return -1
        if load_i64(header_base, rid * 32) == _NATIVE_MOV:
            return index
        index += 1
    return n


def _native_identity_label_ready(p) -> bool:
    # Only the private stable, already live-validated native producer may
    # use the same suspended-identity contract as the certified host path.
    mask = p.window_mask
    return (mask is not None and mask.valid and mask.ready and not mask.dirty
            and type(p.fragments) is AArch64EmissionFragments
            and type(p.fragments.spans) is CompilerRecordSpanArena
            and p.semantics is p.fragments.semantics
            and type(p.semantics) is sem.AArch64InstructionSemantics
            and not p.semantics.verify_each
            and type(p.ids) is CompilerIntArena
            and type(p.fragments.records) is CompilerIntArena
            and p.ids._address != 0 and p.fragments.records._address != 0)


def _native_next_peephole_label(ids: CompilerIntArena, records: CompilerIntArena,
                                start: int) -> int:
    # Validate scalar owner bounds before any pointer load; the original
    # exact function-label name access remains in _Pass.function_label.
    n: int = ids._length
    record_words: int = records._length
    if (start < 0 or start > n or n < 0 or n > ids._capacity
            or record_words < 0 or record_words > records._capacity
            or record_words % 4 or ids._closed or records._closed
            or ids._address == 0 or records._address == 0):
        return -1
    count: int = record_words // 4
    id_base = int_to_ptr(ids._address)
    record_base = int_to_ptr(records._address)
    index: int = start
    while index < n:
        rid: int = load_i64(id_base, index * 8)
        if rid < 0 or rid >= count:
            return -1
        if load_i64(record_base, rid * 32 + 8) == EMISSION_RECORD_LABEL:
            return index
        index += 1
    return n


def _native_identity_labels_unchanged(p, span: CompilerInt2) -> bool:
    # Every selected dense mode14 branch emits a,b,c,d unchanged and
    # never appends provenance. Deletion is suspended because its liveness
    # proof is incomplete. The private path may avoid computing that
    # unused proof but must retain live provenance validation (_Pass)
    # and the original exact name read, including malformed labels.
    owner: CompilerRecordSpanArena = p.fragments.spans
    ids: CompilerIntArena = p.ids
    records: CompilerIntArena = p.fragments.records
    root: CompilerInt2 = owner._root(span)
    count: int = len(ids)
    if root.second != count:
        return False
    index: int = 0
    while index < count:
        current: int = _native_next_peephole_label(ids, records, index)
        if current < 0:
            return False
        if current == count:
            break
        p.function_label(ids.get_unchecked(current))
        index = current + 1
    # Do not alias a replaced root or owner. The private arena nodes
    # named by a root are immutable; public callbacks never take this path.
    if owner is not p.fragments.spans:
        return False
    after: CompilerInt2 = owner._root(span)
    return root.first == after.first and root.second == after.second


class _SpanOwnerTransfer:
    """One-shot authority issued only by the fresh private native-sink factory.

    Public fragments/sinks never receive it. Holding the carrier must not keep
    the retired owner alive after a successful transfer or a denied attempt.
    """
    def __init__(self, owner: CompilerRecordSpanArena) -> None:
        self.owner: CompilerRecordSpanArena | None = owner
        self.valid: bool = True
        if sys.implementation.name == "cpython":
            self.flat_sequence: bool = False

    def revoke(self) -> None:
        self.valid = False
        self.owner = None
        if sys.implementation.name == "cpython":
            self.flat_sequence = False


class _PeepholeBoundaryRetirement:
    """Private permission for the one peephole-to-CFG ownership boundary."""

    def __init__(self, fragments: AArch64EmissionFragments) -> None:
        self.valid: bool = True
        self.fragments: AArch64EmissionFragments | None = fragments

    def revoke(self) -> None:
        self.valid = False
        self.fragments = None


def _observe_peephole_boundary_permission(permission, phase_timing) -> None:
    if permission is not None and permission.valid and not _owned_timer_is_canonical(phase_timing):
        permission.revoke()


def _retire_owned_peephole_span(fragments, span, permission, phase_timing, run_kind: int = -3):
    """Copy only the latest private run into a fresh owner once.

    Keep the expected marker: a CFG run is unchecked (-2), unlike a
    checked peephole run (-3), and its next consumer still validates it.

    Never mutate or close the previous owner: independently retained roots and
    cursors retain their original generation and sequence. Public/custom paths
    retain the existing persistent owner and validation behavior.
    """
    if sys.implementation.name == "cpython":
        from .self_backend_aarch64_host_flat_sequence import flat_retire
        flat = flat_retire(fragments, span, permission, phase_timing, run_kind)
        if flat is not None:
            return flat
    _observe_peephole_boundary_permission(permission, phase_timing)
    if permission is None or not permission.valid:
        return span
    if permission.fragments is not fragments:
        permission.revoke()
        return span
    permission.revoke()
    if type(run_kind) is not int or run_kind not in (-3, -2):
        return span
    old: CompilerRecordSpanArena = fragments.spans
    if (type(fragments) is not AArch64EmissionFragments
            or type(old) is not CompilerRecordSpanArena
            or old.closed or type(old.generation) is not int
            or old.generation < 1 or old.generation >= 0x7fffffff
            or type(span) is not type(CompilerInt2(0, 0))
            or type(span.first) is not int or type(span.second) is not int
            or span.second != old.generation):
        return span
    for arena in (old.nodes, old.spans, old.runs, fragments.records):
        if (type(arena) is not CompilerIntArena or arena._address != 0
                or arena._closed or arena._length != len(arena._values)):
            return span
        if type(arena._values) is not list:
            if sys.implementation.name == "cpython":
                from .self_backend_aarch64_host_flat_sequence import is_packed_host_lane
                if arena is fragments.records and is_packed_host_lane(arena._values):
                    continue
            return span
    if span.first < 0 or span.first >= old.spans._length // 2:
        return span
    root = old._root(span)
    if (type(root.first) is not int or type(root.second) is not int
            or root.first < 0 or root.first >= old.nodes._length // 3):
        return span
    node = old.nodes.get3_unchecked(root.first)
    start = node.second
    count = node.third
    if (type(node.first) is not int or type(start) is not int or type(count) is not int
            or node.first != run_kind or count != root.second or count <= 0
            or start < 0 or start + count > old.runs._length
            or count >= old.runs._length):
        return span
    # Exclude malformed IDs or subclass hooks rather than change their
    # validation order. Do not certify an unchecked CFG run here.
    record_count = fragments.records._length // 4
    index = start
    while index < start + count:
        value = old.runs._values[index]
        if type(value) is not int or value < 0 or value >= record_count:
            return span
        index += 1
    pending = CompilerRecordSpanArena()
    try:
        pending.generation = old.generation + 1
        result = pending.new_span()
        pending.runs.extend_from(old.runs, start, count)
        pending._publish_run(result, pending._root(result), 0, count, run_kind)
    except BaseException:
        try:
            pending.close()
        except Exception:
            pass
        raise
    fragments.spans = pending
    return result


class _Pass:
    # A pass built without __init__ shares no decoded records.
    decoded_limit: int = 0
    host_headers = None
    host_header_limit: int = 0
    window_mask: NecessaryWindowMask | None = None

    def __init__(
        self, fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
        span, window_mask: NecessaryWindowMask | None = None,
    ):
        if sys.implementation.name == "cpython":
            from .self_backend_aarch64_host_flat_sequence import init_flat_pass
            if init_flat_pass(self, fragments, semantics, span, window_mask):
                return
        self.window_mask = window_mask
        self.fragments: AArch64EmissionFragments = fragments
        self.semantics: sem.AArch64InstructionSemantics = semantics
        # The opcode view shared with TypedPassContext (see its
        # decoded_limit): records older than this pass never change.
        shared = semantics is fragments.semantics and not semantics.verify_each
        self.decoded_limit: int = fragments.records._length // 4 if shared else 0
        # Appended replacements do not invalidate the previously validated prefix.
        self.host_header_limit = min(self.decoded_limit, semantics.complete_records)
        self.host_headers = _exact_host_headers(fragments, semantics, self.host_header_limit)
        self.opcodes: dict = fragments.decoded_opcodes
        self.token_lists: dict = fragments.decoded_tokens
        self.ids = CompilerIntArena()
        try:
            self.output = CompilerIntArena()
        except Exception:
            self.ids.close()
            raise
        try:
            # A checked run is a previous pass's output: that pass validated
            # each ID against these same records and semantics, and every
            # replacement was validated when appended. Other spans are still
            # validated record by record. The CFG stage revalidates the whole
            # module before publication.
            checked = semantics is fragments.semantics and fragments.spans.is_checked_run(span)
            fragments.copy_record_ids(span, self.ids)
            records = fragments.records
            record_count = len(records) // 4
            index = len(self.ids) if checked else 0
            capture_native = (window_mask is not None and window_mask.valid and not window_mask.ready
                              and self.ids._address != 0 and not checked)
            if window_mask is not None and not window_mask.ready and (
                    fragments.spans.length(span) != len(self.ids)
                    or checked and self.ids._address != 0):
                window_mask.revoke()
            if (not checked and semantics is fragments.semantics and not semantics.verify_each
                    and getattr(semantics, "complete_records", -1) == record_count
                    and self.ids._address == 0 and type(self.ids._values) is list
                    and self.ids._length > 0):
                # require_complete already validated every record's header
                # (the typed passes start with it); only the IDs remain.
                if min(self.ids._values) >= 0 and max(self.ids._values) < record_count:
                    index = len(self.ids)
            if (capture_native and window_mask is not None
                    and _native_initial_window_ready(fragments, semantics, self.ids, window_mask, record_count)):
                initial: CompilerInt4 = _native_initial_window_state(
                    self.ids, records, semantics.headers, semantics.tokens,
                )
                if initial.first >= 0:
                    window_mask.possible = initial.first
                    window_mask.prior1 = initial.second
                    window_mask.prior2 = initial.third
                    window_mask.prior3 = initial.fourth
                    index = len(self.ids)
            while index < len(self.ids):
                record_id = self.ids.get_unchecked(index)
                if record_id >= record_count:
                    raise EncodeError("AArch64 fragment record ID is invalid")
                encoded: CompilerInt4 = records.get4_unchecked(record_id)
                if encoded.second >= 0:
                    header: CompilerInt4 = semantics.require_header(record_id)
                    if capture_native and window_mask is not None:
                        window_mask.observe_initial(header.first)
                elif capture_native and window_mask is not None:
                    if encoded.second not in (EMISSION_RECORD_LABEL, EMISSION_RECORD_EMPTY,
                                               EMISSION_RECORD_DIRECTIVE, EMISSION_RECORD_MEMORY_PAIR_BARRIER):
                        window_mask.revoke()
                    window_mask.observe_initial(0)
                index += 1
            if capture_native and window_mask is not None:
                window_mask.finish_initial()
            self.result = fragments.new_fragment()
        except Exception:
            self.output.close()
            self.ids.close()
            raise

    def close(self):
        if sys.implementation.name == "cpython":
            from .self_backend_aarch64_host_flat_sequence import detach_flat_pass
            detach_flat_pass(self)
        self.output.close()
        self.ids.close()

    def rid(self, index):
        return self.ids.get_unchecked(index) if 0 <= index < self.ids._length else -1

    def code(self, rid: int) -> CompilerInt4:
        return self.fragments.records.get4_unchecked(rid)

    def op(self, rid):
        if rid < 0:
            return ""
        if rid < self.decoded_limit:
            if self.host_headers is not None and rid < self.host_header_limit:
                return sem.OPCODE_NAMES[self.host_headers[rid * 4]]
            cache = self.opcodes
            if rid in cache:
                return cache[rid]
            decoded = self._decode_op(rid)
            cache[rid] = decoded
            return decoded
        return self._decode_op(rid)

    def _decode_op(self, rid):
        code: CompilerInt4 = self.code(rid)
        if code.second < 0:
            return ""
        names = sem.OPCODE_NAMES
        header: CompilerInt4 = self.semantics.require_header(rid)
        return names[header.first]

    def tokens(self, rid):
        if rid < 0:
            return []
        if rid < self.decoded_limit:
            # A fresh list each time: changed_register edits its copy.
            cache = self.token_lists
            if rid in cache:
                return list(cache[rid])
            decoded = self._decode_tokens(rid)
            cache[rid] = tuple(decoded)
            return decoded
        return self._decode_tokens(rid)

    def _decode_tokens(self, rid):
        code: CompilerInt4 = self.code(rid)
        if code.second < 0:
            return []
        header: CompilerInt4 = self.semantics.require_header(rid)
        # require_header validates the whole span, including address children.
        # Copy its values once; operand() would revalidate that entire span for
        # every token. Keep validation per call, never cache across mutations.
        return [self.semantics.tokens.get4_unchecked(header.third + i)
                for i in range(header.fourth)]

    def register(self, rid, index):
        tokens = self.tokens(rid)
        if index >= len(tokens) or tokens[index].first != sem.TOKEN_REGISTER:
            return -1
        return tokens[index].second

    def stack(self, rid, opcode):
        # op() still validates every operand, even for a nonmatching opcode.
        # Avoid copying that span unless this stack operation can match.
        if self.op(rid) != opcode:
            return None
        t = self.tokens(rid)
        if len(t) != 4:
            return None
        if (t[0].first != sem.TOKEN_REGISTER or t[1].first != sem.TOKEN_ADDRESS
            or t[1].second != sem.ADDRESS_OFFSET or t[1].third != 2
            or t[2].first != sem.TOKEN_REGISTER or t[2].second != 29
            or t[3].first != sem.TOKEN_IMMEDIATE):
            return None
        # Preserve the literal '#-' prefix, including negative zero and radix.
        if not (t[3].fourth & sem.IMMEDIATE_HASH) or not (
            t[3].second < 0 or t[3].fourth & sem.IMMEDIATE_NEGATIVE_ZERO
        ):
            return None
        return t[0].second, t[3]

    def move(self, rid):
        if self.op(rid) != "mov" or len(self.tokens(rid)) != 2:
            return None
        dest, src = self.register(rid, 0), self.register(rid, 1)
        if dest < 0 or src < 0 or _class(dest) not in ("w", "x"):
            return None
        return (dest, src) if dest != src and _class(dest) == _class(src) else None

    def compare(self, rid):
        if self.op(rid) != "cmp" or len(self.tokens(rid)) != 2:
            return None
        lhs, rhs = self.register(rid, 0), self.register(rid, 1)
        if lhs >= 0 and rhs >= 0 and _class(lhs) in ("w", "x") and _class(lhs) == _class(rhs):
            return lhs, rhs
        return None

    def zero(self, rid):
        t = self.tokens(rid)
        if self.op(rid) != "movz" or len(t) not in (2, 3):
            return -1
        r = self.register(rid, 0)
        if r < 0 or _class(r) not in ("w", "x"):
            return -1
        if not _same(t[1], CompilerInt4(sem.TOKEN_IMMEDIATE, 0, 10, sem.IMMEDIATE_HASH)):
            return -1
        if len(t) == 3 and not _same(t[2], CompilerInt4(sem.TOKEN_SHIFT, 0, 0, 1)):
            return -1
        return r

    def cset(self, rid):
        t = self.tokens(rid)
        r = self.register(rid, 0)
        if self.op(rid) == "cset" and len(t) == 2 and r >= 0 and _class(r) == "w" and t[1].first == sem.TOKEN_CONDITION:
            return r, sem.CONDITION_NAMES[t[1].second]
        return None

    def branch(self, rid):
        t = self.tokens(rid)
        r = self.register(rid, 0)
        if self.op(rid) in ("cbz", "cbnz") and len(t) == 2 and r >= 0 and _class(r) in ("w", "x") and t[1].first == sem.TOKEN_SYMBOL:
            return self.op(rid), r, t[1]
        return None

    def token_uses(self, token, reg):
        if token.first == sem.TOKEN_REGISTER:
            return token.second == reg
        if token.first == sem.TOKEN_SYMBOL:
            return sem.semantic_symbol_uses_register(self.fragments.symbol_names[token.second], reg)
        return False

    def store_address_uses(self, rid, reg):
        # Removing the preceding definition must not change the store address.
        # A W definition also changes X, so check the other-width alias too.
        for token in self.tokens(rid)[1:]:
            if self.token_uses(token, reg) or self.token_uses(token, _alias(reg)):
                return True
        return False

    def store_replacement_safe(self, rid, reg):
        # Rt encoding 31 means ZR, never SP. Also avoid introducing a new
        # constrained-unpredictable Rt/Rn overlap on writeback stores.
        if reg in (sem.REGISTER_SP, sem.REGISTER_WSP):
            return False
        tokens = self.tokens(rid)
        for index in range(1, len(tokens) - 1):
            token = tokens[index]
            if token.first == sem.TOKEN_ADDRESS and token.second in (sem.ADDRESS_PREINDEX, sem.ADDRESS_POSTINDEX):
                base = tokens[index + 1]
                if self.token_uses(base, reg) or self.token_uses(base, _alias(reg)):
                    return False
        return True

    def effect(self, rid, reg):
        op = self.op(rid)
        if not op:
            return 0
        t = self.tokens(rid)
        aliases = (reg, _alias(reg))
        lse = op.startswith(("ldadd", "ldclr", "ldeor", "ldset", "ldsmax", "ldsmin", "ldumax", "ldumin", "swp"))
        cas = op.startswith("cas")
        defines = False
        source = t
        if lse:
            defines = self.register(rid, 1) in aliases
            source = t[:1] + t[2:]
        elif cas:
            defines = self.register(rid, 0) in aliases
        elif op not in _NO_DEFINE and not op.startswith("b."):
            defines = self.register(rid, 0) in aliases
            if defines and op not in ("movk", "bfi", "bfxil"):
                source = t[1:]
        for token in source:
            if any(self.token_uses(token, alias) for alias in aliases):
                return 1
        return 2 if defines else 0

    def function_label(self, rid):
        if rid < 0:
            return False
        code: CompilerInt4 = self.code(rid)
        if code.second != EMISSION_RECORD_LABEL:
            return False
        names = self.fragments.symbol_names
        label_code: CompilerInt4 = self.code(rid)
        name = names[label_code.first]
        return bool(name) and not name.startswith((" ", ".", "L_"))

    def boundary(self, rid):
        code: CompilerInt4 = self.code(rid)
        if code.second in (EMISSION_RECORD_DIRECTIVE, EMISSION_RECORD_MEMORY_PAIR_BARRIER):
            return True
        if code.second == EMISSION_RECORD_LABEL:
            name = self.fragments.symbol_names[code.first]
            return name.startswith(("L_", ".")) or self.function_label(rid)
        return False

    def dead(self, start, reg, calls=False):
        for i in range(start, len(self.ids)):
            rid = self.rid(i)
            op = self.op(rid)
            if self.boundary(rid):
                return False
            if op == "bl" or op.startswith("ret"):
                return calls
            if op in ("b", "cbz", "cbnz", "tbz", "tbnz", "blr", "br") or op.startswith("b."):
                return False
            effect = self.effect(rid, reg)
            if effect:
                return effect == 2
        return True

    def false_path(self, start):
        while start < len(self.ids):
            code: CompilerInt4 = self.code(self.rid(start))
            if code.second != EMISSION_RECORD_EMPTY:
                break
            start += 1
        return start == len(self.ids) or self.op(self.rid(start)) == "b" or self.op(self.rid(start)).startswith("ret")

    def new(self, op, tokens, word, family=EMITTED_INSTRUCTION_SCALAR, fixup=0, symbol=-1):
        return sem.append_semantic_instruction(
            self.fragments, self.semantics, self.result,
            CompilerInt4(word, family, fixup, symbol), sem.semantic_opcode_id(op),
            sem.FORM_CANONICAL, tokens,
        )

    def changed_register(self, rid, token_index, value, bit_offset):
        # Source provenance proves the selected field: scalar Rd/Rt, Rn, or
        # CBZ/CBNZ Rt. No opcode or source-form eligibility comes from bits.
        t = self.tokens(rid)
        t[token_index] = _reg(value)
        code: CompilerInt4 = self.code(rid)
        word = (code.first & ~(31 << bit_offset)) | (_number(value) << bit_offset)
        if bit_offset == 5 and value == sem.REGISTER_WSP and t[2].first == sem.TOKEN_REGISTER:
            # Moving WSP into Rn selects the extended-register ADD/SUB form;
            # merely replacing Rn bits would instead read WZR.
            if len(t) != 3:
                raise EncodeError("typed arithmetic WSP with shift needs explicit encoding")
            word = encode_emitted_addsub_register_parts(
                self.op(rid), _spelling(t[0].second), _spelling(value),
                _spelling(t[2].second),
            )
        return self.new(self.op(rid), t, word, code.second, code.third, code.fourth)

    def new_move(self, dest, src, byte=False):
        if byte:
            if _class(dest) != "w" or _class(src) != "w":
                return -2
            t = [_reg(dest), _reg(src), CompilerInt4(sem.TOKEN_IMMEDIATE, 255, 16, sem.IMMEDIATE_HASH)]
            return self.new("and", t, encode_producer_immediate("and", _spelling(dest), _spelling(src), 255))
        # ADD-immediate names SP at register 31; ORR names ZR there.
        if (dest == sem.REGISTER_WSP and src == sem.REGISTER_WZR) or (dest == sem.REGISTER_WZR and src == sem.REGISTER_WSP):
            return -2
        # A W self-move still clears the upper half of its X register.
        if dest == src and _class(dest) != "w":
            return -1
        if _class(dest) != _class(src):
            return -2
        if _class(dest) in ("w", "x"):
            return self.new("mov", [_reg(dest), _reg(src)], encode_emitted_move_register_parts(_spelling(dest), _spelling(src)), EMITTED_INSTRUCTION_MOVE)
        if _class(dest) in ("s", "d"):
            return self.new("fmov", [_reg(dest), _reg(src)], encode_producer_registers("fmov", _spelling(dest), _spelling(src)))
        return -2

    def new_branch(self, op, symbol, reg=-1):
        t = [symbol] if reg < 0 else [_reg(reg), symbol]
        kind = STRUCTURED_FIXUP_BRANCH26 if op == "b" else STRUCTURED_FIXUP_BRANCH19
        word = encode_emitted_branch_base_parts(op, "" if reg < 0 else _spelling(reg))
        return self.new(op, t, word, fixup=kind, symbol=symbol.second)

    def finish(self):
        if sys.implementation.name == "cpython":
            from .self_backend_aarch64_host_flat_sequence import finish_flat_pass
            flat = finish_flat_pass(self)
            if flat is not None:
                return flat
        if self.window_mask is not None:
            self.window_mask.finish_edits(self.output, self.semantics.headers)
        # New records were transactionally staged on result; the returned root
        # is rebuilt from selected IDs so staging cannot duplicate instructions.
        result = self.fragments.new_fragment()
        self.fragments.spans.append_ids(result, self.output, self.semantics is self.fragments.semantics)
        return result


def _run(fragments, semantics, span, mode, owned_matcher_only: bool = False, window_mask: NecessaryWindowMask | None = None):
    p = _Pass(fragments, semantics, span, window_mask) if window_mask is not None else _Pass(fragments, semantics, span)
    try:
        # Both native routes need the private window mask: the default route
        # (window_mask None) keeps the frozen matcher, which
        # tests/python/default_oracle_specialization.py proves.
        if (window_mask is not None and mode == 14 and not owned_matcher_only
                and _native_identity_label_ready(p)
                and _native_identity_labels_unchanged(p, span)):
            return _typed_unchanged_span(fragments, span)
        changed = False
        index = 0
        retained_start: int = 0 if window_mask is not None and window_mask.valid and not owned_matcher_only and mode != 9 and mode != 14 else -1
        function_end = 0
        in_function = False
        loaded = []
        if owned_matcher_only is not False:
            sparse_positions: list[int] = []
            sparse_cursor: int = 0
        if owned_matcher_only and mode in (3, 4, 6, 7, 10):
            # Phase-local necessary-opcode superset after full live validation.
            mov_opcode: int = sem.semantic_opcode_id("movz" if mode == 3 else "mov")
            cmp_opcode: int = sem.semantic_opcode_id("cmp")
            cbz_opcode: int = sem.semantic_opcode_id("cbz")
            cbnz_opcode: int = sem.semantic_opcode_id("cbnz")
            stur_opcode: int = sem.semantic_opcode_id("stur")
            str_opcode: int = sem.semantic_opcode_id("str")
            sturb_opcode: int = sem.semantic_opcode_id("sturb")
            strb_opcode: int = sem.semantic_opcode_id("strb")
            scan: int = 0
            # The host scans only the positions holding mov_opcode.
            scans = _host_positions(p, (mov_opcode,))
            scan_cursor: int = 0
            while scan + 1 < len(p.ids):
                if scans is not None:
                    if scan_cursor >= len(scans) or scans[scan_cursor] + 1 >= len(p.ids):
                        break
                    scan = scans[scan_cursor]
                    scan_cursor += 1
                first_id: int = p.ids._values[scan]
                second_id: int = p.ids._values[scan + 1]
                if (fragments.records._values[first_id * 4 + 1] >= 0
                    and semantics.headers._values[first_id * 4] == mov_opcode
                    and fragments.records._values[second_id * 4 + 1] >= 0):
                    next_opcode: int = semantics.headers._values[second_id * 4]
                    if ((mode == 6 and next_opcode == cmp_opcode)
                        or (mode == 7 and next_opcode in (cbz_opcode, cbnz_opcode))
                        or (mode == 10 and next_opcode == mov_opcode)
                        or (mode in (3, 4) and next_opcode in (stur_opcode, str_opcode, sturb_opcode, strb_opcode))):
                        sparse_positions.append(scan)
                scan += 1
        if owned_matcher_only and mode in (9, 13, 14):
            # Mode 9 rewrites at a mov, mode 13 at a cmp or fcmp; the
            # identity mode 14 checks function labels, which are records
            # without an instruction header.
            if mode == 9:
                first_opcodes = (sem.semantic_opcode_id("mov"),)
            elif mode == 13:
                first_opcodes = (sem.semantic_opcode_id("cmp"), sem.semantic_opcode_id("fcmp"))
            else:
                first_opcodes = (0,)
            sparse_positions = _host_positions(p, first_opcodes)
            if sparse_positions is None:
                sparse_positions = list(range(len(p.ids)))
        native_sparse: bool = window_mask is not None and _native_sparse_window_ready(p, mode, retained_start)
        while index < len(p.ids):
            if native_sparse and (window_mask is None or not window_mask.valid or not window_mask.ready):
                # Selected rewrites publish their dirty window through the
                # same monotone summary; revocation is irreversible. Resume
                # the exact ordinary scan at the current index, never reusing
                # native prefilter authority after it was lost.
                native_sparse = False
            if native_sparse:
                # Retained-prefix modes replay skipped IDs at rewrite sites.
                # Mode9 instead copies them immediately because its matcher
                # observes prior output; no-rewrite roots remain snapshots.
                next_index: int = (_native_next_scratch_move(
                    p.ids, p.semantics.headers, index,
                ) if mode == 9 else _native_next_peephole_candidate(
                    p.ids, p.semantics.headers, index, mode,
                ))
                if next_index < 0:
                    native_sparse = False
                elif next_index > index:
                    if mode == 9:
                        # Unlike retained-prefix passes, this matcher reads
                        # and truncates the previous selected output. Publish
                        # every skipped ID before the unchanged matcher runs.
                        p.output.extend_from(p.ids, index, next_index - index)
                    index = next_index
                    if index >= len(p.ids):
                        break
            if owned_matcher_only and mode in (3, 4, 6, 7, 9, 10, 13, 14):
                while sparse_cursor < len(sparse_positions) and sparse_positions[sparse_cursor] < index:
                    sparse_cursor += 1
                if sparse_cursor >= len(sparse_positions) or sparse_positions[sparse_cursor] != index:
                    # Copy every ID up to the next candidate at once.
                    stop: int = sparse_positions[sparse_cursor] if sparse_cursor < len(sparse_positions) else len(p.ids)
                    if stop <= index:
                        stop = index + 1
                    p.output.extend_from(p.ids, index, stop - index)
                    index = stop
                    continue
            a, b, c, d = (p.rid(index + n) for n in range(4))
            replacement = -2
            consumed = 0
            dirty_start: int = -1
            if mode in (1, 2):
                last = b if mode == 1 else c
                if last >= 0:
                    middle = None
                    if mode == 2:
                        middle = p.stack(b, "ldur") or p.stack(b, "ldurb")
                    for store_op, load_op in (("stur", "ldur"), ("sturb", "ldurb")):
                        store, load = p.stack(a, store_op), p.stack(last, load_op)
                        if store is None or load is None or not _same(store[1], load[1]):
                            continue
                        if mode == 2 and (middle is None or middle[0] in (29, 61, sem.REGISTER_FP) or _same(middle[1], store[1]) or _forward_alias(middle[0]) == _forward_alias(store[0])):
                            continue
                        replacement = p.new_move(load[0], store[0], load_op == "ldurb")
                        if replacement != -2:
                            if retained_start >= 0 and retained_start < index:
                                p.output.extend_from(p.ids, retained_start, index - retained_start)
                                retained_start = index
                            dirty_start = len(p.output)
                            p.output.append(a)
                            if mode == 2:
                                p.output.append(b)
                            consumed = mode + 1
                            break
            elif mode in (3, 4) and b >= 0:
                zero = p.zero(a) if not owned_matcher_only or mode == 3 else -1
                move = p.move(a) if not owned_matcher_only or mode == 4 else None
                old = zero if mode == 3 else (move[0] if move else -1)
                if (old >= 0 and _scratch(old) and p.op(b) in ("stur", "str", "sturb", "strb") and p.register(b, 0) == old and not p.store_address_uses(b, old)
                    and (mode == 3 or p.store_replacement_safe(b, move[1]))
                    and p.dead(index + 2, old)):
                    new = (sem.REGISTER_WZR if _class(old) == "w" else sem.REGISTER_XZR) if mode == 3 else move[1]
                    replacement = p.changed_register(b, 0, new, 0)
                    consumed = 2
            elif mode in (5, 6) and b >= 0:
                compare = p.compare(b)
                zero = p.zero(a) if not owned_matcher_only or mode == 5 else -1
                move = p.move(a) if not owned_matcher_only or mode != 6 or compare is not None else None
                if compare is not None:
                    lhs, rhs = compare
                    if mode == 5 and zero >= 0 and rhs == zero and lhs != zero and lhs not in (sem.REGISTER_XZR, sem.REGISTER_WZR) and p.dead(index + 2, zero):
                        replacement = p.new("cmp", [_reg(lhs), CompilerInt4(sem.TOKEN_IMMEDIATE, 0, 10, sem.IMMEDIATE_HASH)], encode_emitted_compare_immediate_parts(_spelling(lhs), 0))
                        consumed = 2
                    if mode == 6 and move and _scratch(move[0]) and move[0] in (lhs, rhs) and not (rhs == move[0] and move[1] == sem.REGISTER_WSP) and p.dead(index + 2, move[0]):
                        lhs = move[1] if lhs == move[0] else lhs
                        rhs = move[1] if rhs == move[0] else rhs
                        replacement = p.new("cmp", [_reg(lhs), _reg(rhs)], encode_emitted_compare_register_parts(_spelling(lhs), _spelling(rhs)))
                        consumed = 2
            elif mode == 7 and b >= 0:
                if owned_matcher_only:
                    move = p.move(a)
                    branch = p.branch(b) if move is not None else None
                else:
                    move, branch = p.move(a), p.branch(b)
                if move and branch and move[0] == branch[1] and _class(move[0]) == "w" and _class(move[1]) == "w" and move[1] != sem.REGISTER_WSP and _scratch(move[0]) and p.false_path(index + 2):
                    replacement = p.new_branch(branch[0], branch[2], move[1])
                    # The taken target may observe the scratch definition.
                    if retained_start >= 0 and retained_start < index:
                        p.output.extend_from(p.ids, retained_start, index - retained_start)
                        retained_start = index
                    dirty_start = len(p.output)
                    p.output.append(a)
                    consumed = 2
            elif mode == 8 and b >= 0:
                move = p.move(a)
                t = p.tokens(b)
                dest, lhs = p.register(b, 0), p.register(b, 1)
                if (move and p.op(b) in ("add", "sub") and len(t) >= 3
                    and dest >= 0 and lhs >= 0 and _class(dest) in ("w", "x")
                    and _class(dest) == _class(lhs) and dest == lhs == move[0]
                    and _scratch(dest) and not any(p.token_uses(token, dest) for token in t[2:])):
                    replacement = p.changed_register(b, 1, move[1], 5)
                    consumed = 2
            elif mode == 9:
                move = p.move(a)
                if move and len(p.output) and _scratch(move[1]) and _spelling(move[0])[1:] not in ("sp", "zr") and p.dead(index + 1, move[1], True):
                    previous = p.output.get_unchecked(len(p.output) - 1)
                    t = p.tokens(previous)
                    if (p.op(previous) in _RENAMEABLE and len(t) >= 2
                        and p.register(previous, 0) == move[1]
                        and not any(token.first == sem.TOKEN_ADDRESS and token.second in (sem.ADDRESS_PREINDEX, sem.ADDRESS_POSTINDEX) for token in t[1:])):
                        p.output.truncate(len(p.output) - 1)
                        dirty_start = len(p.output)
                        if p.op(previous) == "mov" and len(t) == 2 and p.register(previous, 1) == move[0]:
                            replacement = p.new_move(move[0], move[0])
                        else:
                            replacement = p.changed_register(previous, 0, move[0], 0)
                        consumed = 1
            elif mode == 10 and b >= 0:
                if owned_matcher_only:
                    first = p.move(a)
                    second = p.move(b) if first is not None else None
                else:
                    first, second = p.move(a), p.move(b)
                if first and second and first[0] == second[1] and _scratch(first[0]) and p.dead(index + 2, first[0], True):
                    replacement = p.new_move(second[0], first[1])
                    if replacement != -2:
                        consumed = 2
            elif mode == 11 and b >= 0:
                zero, branch = p.zero(a), p.branch(b)
                if zero >= 0 and branch and branch[1] == zero:
                    replacement = p.new_branch("b", branch[2]) if branch[0] == "cbz" else a
                    # The taken target can still observe the zero definition.
                    if branch[0] == "cbz":
                        if retained_start >= 0 and retained_start < index:
                            p.output.extend_from(p.ids, retained_start, index - retained_start)
                            retained_start = index
                        dirty_start = len(p.output)
                        p.output.append(a)
                    consumed = 2
            elif mode == 12 and d >= 0:
                cset, store, branch = p.cset(a), p.stack(b, "sturb"), p.branch(d)
                t = p.tokens(c)
                dst, src = p.register(c, 0), p.register(c, 1)
                if (cset and store and branch and p.op(c) == "and" and len(t) == 3
                    and dst >= 0 and src >= 0 and _class(dst) == _class(src) == "w"
                    and _same(t[2], CompilerInt4(sem.TOKEN_IMMEDIATE, 255, 16, sem.IMMEDIATE_HASH))
                    and store[0] == src == cset[0] and branch[1] == dst and dst == src):
                    if retained_start >= 0 and retained_start < index:
                        p.output.extend_from(p.ids, retained_start, index - retained_start)
                        retained_start = index
                    dirty_start = len(p.output)
                    p.output.append(a)
                    p.output.append(b)
                    replacement = p.new_branch(branch[0], branch[2], cset[0])
                    consumed = 4
            elif mode == 13 and d >= 0 and p.op(a) in ("cmp", "fcmp"):
                cset, store, branch = p.cset(b), p.stack(c, "sturb"), p.branch(d)
                if cset and store and branch:
                    cond = cset[1] if branch[0] == "cbnz" else _INVERSE.get(cset[1], "")
                    if cond and store[0] == branch[1] == cset[0]:
                        if retained_start >= 0 and retained_start < index:
                            p.output.extend_from(p.ids, retained_start, index - retained_start)
                            retained_start = index
                        dirty_start = len(p.output)
                        p.output.append(a)
                        p.output.append(b)
                        p.output.append(c)
                        replacement = p.new_branch("b." + cond, branch[2])
                        consumed = 4
            elif owned_matcher_only is not False and mode == 14 and owned_matcher_only:
                # The suspended rewrite is an identity; retain event-name checks.
                p.function_label(a)
            elif mode == 14:
                # The original pass preserves the prefix before the first
                # function and partitions at function labels, not sections.
                if p.function_label(a):
                    in_function = True
                    function_end = index + 1
                    while function_end < len(p.ids) and not p.function_label(p.rid(function_end)):
                        function_end += 1
                    loaded = []
                    for j in range(index, function_end):
                        load = p.stack(p.rid(j), "ldurb")
                        if load:
                            loaded.append(load[1])
                if in_function and index + 3 < function_end and p.op(a) in ("cmp", "fcmp"):
                    cset, store = p.cset(b), p.stack(c, "sturb")
                    if cset and store and p.op(d).startswith("b.") and store[0] == cset[0] and not any(_same(store[1], offset) for offset in loaded):
                        if retained_start >= 0 and retained_start < index:
                            p.output.extend_from(p.ids, retained_start, index - retained_start)
                            retained_start = index
                        dirty_start = len(p.output)
                        p.output.append(a)
                        # Register liveness and aliased stack loads are not
                        # proved by the textual-offset load inventory.
                        p.output.append(b)
                        p.output.append(c)
                        replacement = d
                        consumed = 4
            if consumed:
                changed = True
                if retained_start >= 0 and retained_start < index:
                    p.output.extend_from(p.ids, retained_start, index - retained_start)
                if dirty_start < 0:
                    dirty_start = len(p.output)
                if replacement >= 0:
                    p.output.append(replacement)
                if window_mask is not None:
                    window_mask.note_edit(dirty_start, len(p.output))
                index += consumed
                if retained_start >= 0:
                    retained_start = index
            else:
                if retained_start < 0:
                    p.output.append(a)
                index += 1
        if not changed and _typed_span_length(fragments, span) == len(p.ids):
            # No rewrite selected: keep a distinct mutable root, but snapshot
            # the immutable input tree instead of copying every record ID.
            # A corrupted root count still takes the old rebuilding path.
            return _typed_unchanged_span(fragments, span)
        if retained_start >= 0 and retained_start < index:
            p.output.extend_from(p.ids, retained_start, index - retained_start)
        return p.finish()
    finally:
        p.close()


def forward_adjacent_stack_store_load(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 1)


def forward_one_intervening_stack_store_load(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 2)


def fold_zero_store_source(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 3)


def fold_mov_store_source(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 4)


def fold_zero_compare_immediate(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 5)


def fold_mov_compare_source(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 6)


def fold_mov_zero_branch_source(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 7)


def fold_mov_arith_self_update(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 8)


def fold_sign_extending_load(fragments, semantics, span, *, _window_mask: NecessaryWindowMask | None = None):
    """``ldr``/``ldur wN, [xB{, #imm}]`` then ``sxtw xM, wN`` -> ``ldrsw xM``.

    ``ldur`` becomes ``ldursw``. With M == N both leave the same register
    state; otherwise wN must be a scratch that is dead after the pair. Only an
    x base with a plain immediate qualifies, as in the text counterpart
    (``_fold_sign_extending_load``). Kept outside the frozen ``_run``.
    """
    p = _Pass(fragments, semantics, span, _window_mask) if _window_mask is not None else _Pass(fragments, semantics, span)
    try:
        changed = False
        index = 0
        candidates = _host_positions(p, (sem.semantic_opcode_id("ldr"), sem.semantic_opcode_id("ldur")))
        cursor = 0
        while index < p.ids._length:
            if candidates is not None:
                cursor, stop = _host_copy_to_candidate(p, candidates, cursor, index, True)
                if stop > index:
                    index = stop
                    continue
            a = p.rid(index)
            b = p.rid(index + 1) if index + 1 < p.ids._length else -1
            replacement = -2
            # Words first: only an LDR/LDUR W (unsigned or unscaled offset)
            # followed by SXTW (SBFM X, #0, #31) can match, so the validated
            # opcode lookups below run for those pairs alone.
            load_op = ""
            if b >= 0:
                code_a: CompilerInt4 = p.code(a)
                word_a = code_a.first
                if code_a.second >= 0 and (
                    (word_a & 0xFFC00000) == 0xB9400000 or (word_a & 0xFFE00C00) == 0xB8400000
                ):
                    code_b: CompilerInt4 = p.code(b)
                    if code_b.second >= 0 and (code_b.first & 0xFFFFFC00) == 0x93407C00:
                        load_op = p.op(a)
            if load_op in ("ldr", "ldur") and p.op(b) == "sxtw":
                t = p.tokens(a)
                narrow, wide, source = p.register(a, 0), p.register(b, 0), p.register(b, 1)
                if (narrow >= 0 and wide >= 0 and source == narrow
                        and _class(narrow) == "w" and _class(wide) == "x"
                        and len(p.tokens(b)) == 2
                        and len(t) in (3, 4) and t[1].first == sem.TOKEN_ADDRESS
                        and t[1].third == len(t) - 2
                        and t[1].second in (sem.ADDRESS_BASE, sem.ADDRESS_OFFSET)
                        and t[2].first == sem.TOKEN_REGISTER and _class(t[2].second) == "x"
                        and (len(t) == 3 or t[3].first == sem.TOKEN_IMMEDIATE)
                        and (_number(narrow) == _number(wide)
                             or (_scratch(narrow) and p.dead(index + 2, narrow, True)))):
                    signed_op = "ldrsw" if load_op == "ldr" else "ldursw"
                    immediate = t[3].second if len(t) == 4 else 0
                    try:
                        word = encode_emitted_load_store_parts(
                            signed_op, _spelling(wide), _spelling(t[2].second), immediate,
                        )
                    except EncodeError:
                        word = -1
                    if word >= 0:
                        family = (EMITTED_INSTRUCTION_UNSCALED if signed_op == "ldursw"
                                  else EMITTED_INSTRUCTION_SCALAR)
                        replacement = p.new(signed_op, [_reg(wide)] + list(t[1:]), word, family)
            if replacement >= 0:
                dirty_start = len(p.output)
                p.output.append(replacement)
                if _window_mask is not None:
                    _window_mask.note_edit(dirty_start, len(p.output))
                changed = True
                index += 2
            else:
                p.output.append(a)
                index += 1
        if not changed and _typed_span_length(fragments, span) == len(p.ids):
            return _typed_unchanged_span(fragments, span)
        return p.finish()
    finally:
        p.close()


def fold_scratch_def_into_move(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 9)


def fold_mov_mov_chain(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 10)


def fold_zero_test_branch(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 11)


def fold_forwarded_cset_branch(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 12)


def fold_cset_zero_branch(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 13)


def drop_dead_cset_branch_stores(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2,
) -> CompilerInt2:
    return _run(fragments, semantics, span, 14)


def _observe_window_mask(summary: NecessaryWindowMask | None, phase_timing) -> NecessaryWindowMask | None:
    if summary is None or not summary.valid:
        return None
    if phase_timing is not None:
        from .indexed_phase_timing import worker_owned_finalize_timing_is_stable
        if not worker_owned_finalize_timing_is_stable(phase_timing):
            summary.revoke()
            return None
    return summary


def _typed_span_length(fragments, span):
    if sys.implementation.name == "cpython":
        from .self_backend_aarch64_host_flat_sequence import flat_span_length
        return flat_span_length(fragments, span)
    return fragments.spans.length(span)


def _typed_unchanged_span(fragments, span):
    if sys.implementation.name == "cpython":
        from .self_backend_aarch64_host_flat_sequence import flat_alias
        return flat_alias(fragments, span)
    result = fragments.new_fragment()
    fragments.extend_fragment(result, span)
    return result


def _snapshot_unchanged_window_span(fragments, span):
    # The private owner established complete live validation. Preserve the
    # old no-rewrite distinct-root result without re-reading every event.
    return _typed_unchanged_span(fragments, span)


def _run_aarch64_typed_peepholes(
    fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics,
    span: CompilerInt2, *, phase_timing=None, owned_stack_windows: bool = False,
    span_owner_transfer: _SpanOwnerTransfer | None = None,
    boundary_retirement: _PeepholeBoundaryRetirement | None = None,
    window_mask: NecessaryWindowMask | None = None,
) -> CompilerInt2:
    """Apply the original ordered first-fourteen module-stream passes."""
    try:
        if window_mask is not None and (semantics is not fragments.semantics or semantics.verify_each):
            window_mask.revoke()
        window_mask = _observe_window_mask(window_mask, phase_timing)
        if span_owner_transfer is not None and not _owned_timer_is_canonical(phase_timing):
            span_owner_transfer.revoke()
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_peephole_validate")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if span_owner_transfer is not None and not _owned_timer_is_canonical(phase_timing):
            span_owner_transfer.revoke()
        semantics.require_complete(fragments.records, len(fragments.symbol_names))
        if span_owner_transfer is not None and not _owned_timer_is_canonical(phase_timing):
            span_owner_transfer.revoke()
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_peephole_validate", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if span_owner_transfer is not None and not _owned_timer_is_canonical(phase_timing):
            span_owner_transfer.revoke()
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_forward_adjacent_stack_store_load")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            if span_owner_transfer is not None and span_owner_transfer.valid:
                span = (_run_owned_stack(fragments, semantics, span, 1, span_owner_transfer, window_mask)
                        if window_mask is not None else _run_owned_stack(fragments, semantics, span, 1, span_owner_transfer))
            else:
                span = (_run_owned_stack(fragments, semantics, span, 1, window_mask=window_mask)
                        if window_mask is not None else _run_owned_stack(fragments, semantics, span, 1))
        else:
            if span_owner_transfer is not None:
                span_owner_transfer.revoke()
            span = (_run(fragments, semantics, span, 1, window_mask=window_mask)
                    if window_mask is not None else forward_adjacent_stack_store_load(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_forward_adjacent_stack_store_load", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_forward_one_intervening_stack_store_load")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            span = (_run_owned_stack(fragments, semantics, span, 2, window_mask=window_mask)
                    if window_mask is not None else _run_owned_stack(fragments, semantics, span, 2))
        else:
            span = (_run(fragments, semantics, span, 2, window_mask=window_mask)
                    if window_mask is not None else forward_one_intervening_stack_store_load(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_forward_one_intervening_stack_store_load", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_fold_zero_store_source")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            span = (_run_owned_store(fragments, semantics, span, 3, window_mask=window_mask)
                    if window_mask is not None else _run_owned_store(fragments, semantics, span, 3))
        else:
            span = (_run(fragments, semantics, span, 3, window_mask=window_mask)
                    if window_mask is not None else fold_zero_store_source(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_fold_zero_store_source", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_fold_mov_store_source")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            span = (_run_owned_store(fragments, semantics, span, 4, window_mask=window_mask)
                    if window_mask is not None else _run_owned_store(fragments, semantics, span, 4))
        else:
            span = (_run(fragments, semantics, span, 4, window_mask=window_mask)
                    if window_mask is not None else fold_mov_store_source(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_fold_mov_store_source", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_fold_zero_compare_immediate")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            span = (_run_owned_zero_compare(fragments, semantics, span, window_mask=window_mask)
                    if window_mask is not None else _run_owned_zero_compare(fragments, semantics, span))
        else:
            span = (_run(fragments, semantics, span, 5, window_mask=window_mask)
                    if window_mask is not None else fold_zero_compare_immediate(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_fold_zero_compare_immediate", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_fold_mov_compare_source")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            span = (_run_owned_move_matchers(fragments, semantics, span, 6, window_mask=window_mask)
                    if window_mask is not None else _run_owned_move_matchers(fragments, semantics, span, 6))
        else:
            span = (_run(fragments, semantics, span, 6, window_mask=window_mask)
                    if window_mask is not None else fold_mov_compare_source(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_fold_mov_compare_source", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_fold_mov_zero_branch_source")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            span = (_run_owned_move_matchers(fragments, semantics, span, 7, window_mask=window_mask)
                    if window_mask is not None else _run_owned_move_matchers(fragments, semantics, span, 7))
        else:
            span = (_run(fragments, semantics, span, 7, window_mask=window_mask)
                    if window_mask is not None else fold_mov_zero_branch_source(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_fold_mov_zero_branch_source", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_fold_mov_arith_self_update")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            span = (_run_owned_arith(fragments, semantics, span, window_mask=window_mask)
                    if window_mask is not None else _run_owned_arith(fragments, semantics, span))
        else:
            span = (_run(fragments, semantics, span, 8, window_mask=window_mask)
                    if window_mask is not None else fold_mov_arith_self_update(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_fold_mov_arith_self_update", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_fold_scratch_def_into_move")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            span = (_run_owned_sparse(fragments, semantics, span, 9, window_mask=window_mask)
                    if window_mask is not None else _run_owned_sparse(fragments, semantics, span, 9))
        else:
            span = (_run(fragments, semantics, span, 9, window_mask=window_mask)
                    if window_mask is not None else fold_scratch_def_into_move(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_fold_scratch_def_into_move", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_fold_mov_mov_chain")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            span = (_run_owned_move_matchers(fragments, semantics, span, 10, window_mask=window_mask)
                    if window_mask is not None else _run_owned_move_matchers(fragments, semantics, span, 10))
        else:
            span = (_run(fragments, semantics, span, 10, window_mask=window_mask)
                    if window_mask is not None else fold_mov_mov_chain(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_fold_mov_mov_chain", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_fold_zero_test_branch")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if window_mask is not None and window_mask.absent(ZERO_TEST):
            span = _snapshot_unchanged_window_span(fragments, span)
        elif owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            span = (_run_owned_zero_branch(fragments, semantics, span, window_mask=window_mask)
                    if window_mask is not None else _run_owned_zero_branch(fragments, semantics, span))
        else:
            span = (_run(fragments, semantics, span, 11, window_mask=window_mask)
                    if window_mask is not None else fold_zero_test_branch(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_fold_zero_test_branch", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_fold_forwarded_cset_branch")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            span = (_run_owned_cset(fragments, semantics, span, window_mask=window_mask)
                    if window_mask is not None else _run_owned_cset(fragments, semantics, span))
        else:
            span = (_run(fragments, semantics, span, 12, window_mask=window_mask)
                    if window_mask is not None else fold_forwarded_cset_branch(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_fold_forwarded_cset_branch", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_fold_cset_zero_branch")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if window_mask is not None and window_mask.absent(CSET_BRANCH):
            span = _snapshot_unchanged_window_span(fragments, span)
        elif owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            span = (_run_owned_sparse(fragments, semantics, span, 13, window_mask=window_mask)
                    if window_mask is not None else _run_owned_sparse(fragments, semantics, span, 13))
        else:
            span = (_run(fragments, semantics, span, 13, window_mask=window_mask)
                    if window_mask is not None else fold_cset_zero_branch(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_fold_cset_zero_branch", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_drop_dead_cset_branch_stores")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if owned_stack_windows and _owned_timer_is_canonical(phase_timing):
            span = (_run_owned_move_matchers(fragments, semantics, span, 14, window_mask=window_mask)
                    if window_mask is not None else _run_owned_move_matchers(fragments, semantics, span, 14))
        else:
            span = (_run(fragments, semantics, span, 14, window_mask=window_mask)
                    if window_mask is not None else drop_dead_cset_branch_stores(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_drop_dead_cset_branch_stores", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            started = phase_timing.begin_backend_finalize("typed_fold_sign_extending_load")
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        if window_mask is not None and window_mask.absent(SIGN_LOAD):
            span = _snapshot_unchanged_window_span(fragments, span)
        else:
            span = (fold_sign_extending_load(fragments, semantics, span, _window_mask=window_mask)
                    if window_mask is not None else fold_sign_extending_load(fragments, semantics, span))
        if phase_timing is not None:
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
            phase_timing.complete_backend_finalize("typed_fold_sign_extending_load", started)
            _observe_peephole_boundary_permission(boundary_retirement, phase_timing)
            window_mask = _observe_window_mask(window_mask, phase_timing)
        return span
    except BaseException:
        if window_mask is not None:
            window_mask.revoke()
        if boundary_retirement is not None:
            boundary_retirement.revoke()
        raise
    finally:
        if span_owner_transfer is not None:
            span_owner_transfer.revoke()

def run_aarch64_typed_peepholes(fragments: AArch64EmissionFragments, semantics: sem.AArch64InstructionSemantics, span: CompilerInt2, *, phase_timing=None) -> CompilerInt2:
    return _run_aarch64_typed_peepholes(fragments, semantics, span, phase_timing=phase_timing)


def _compact_stack_record_snapshot(records) -> bool:
    # Only this fresh local copy is changed. Exact ints have no user finalizers
    # or coercion/comparison hooks; preserve the old layout for all other data.
    if type(records) is not type([]) or len(records) % 4:
        return False
    for value in records:
        if type(value) is not int:
            return False
    count = len(records) // 4
    index = 0
    while index < count:
        records[index] = records[index * 4 + 1]
        index += 1
    del records[count:]
    return True


def _run_owned_stack(fragments, semantics, span, mode, transfer: _SpanOwnerTransfer | None = None, window_mask: NecessaryWindowMask | None = None):
    from .self_backend_aarch64_owned_stack import decide
    if sys.implementation.name == "cpython":
        from .self_backend_aarch64_host_flat_sequence import try_flat_stack
        flat = try_flat_stack(fragments, semantics, span, mode, transfer, window_mask)
        if flat is not None:
            return flat
    # Only the private driver selects this route. Native arena storage retains
    # the original implementation until the owned carrier is independently qualified.
    if fragments.records._address != 0 or semantics.headers._address != 0 or semantics.tokens._address != 0:
        if transfer is not None:
            transfer.revoke()
        return _run(fragments, semantics, span, mode, window_mask=window_mask) if window_mask is not None else _run(fragments, semantics, span, mode)
    old_owner: CompilerRecordSpanArena = fragments.spans
    can_transfer: bool = (transfer is not None and transfer.valid and mode == 1
        and transfer.owner is old_owner and type(old_owner) is CompilerRecordSpanArena
        and type(old_owner.generation) is int and old_owner.generation < 0x7fffffff
        and old_owner.nodes._address == 0 and old_owner.spans._address == 0)
    if transfer is not None and not can_transfer:
        transfer.revoke()
    pending: CompilerRecordSpanArena | None = None
    try:
        p = _Pass(fragments, semantics, span, window_mask) if window_mask is not None else _Pass(fragments, semantics, span)
    except Exception:
        if transfer is not None:
            transfer.revoke()
        raise
    try:
        try:
            record_snapshot = list(fragments.records._values)
            if window_mask is not None and not window_mask.ready:
                for family in set(record_snapshot[1::4]):
                    if family < 0 and family not in (EMISSION_RECORD_LABEL, EMISSION_RECORD_EMPTY,
                                                    EMISSION_RECORD_DIRECTIVE, EMISSION_RECORD_MEMORY_PAIR_BARRIER):
                        window_mask.revoke()
            compact_records = mode == 2 and _compact_stack_record_snapshot(record_snapshot)
            view = (record_snapshot, list(semantics.headers._values), list(semantics.tokens._values))
            index = 0
            changed = False
            # Every window starts with a stack store (owned_stack.decide).
            from .self_backend_aarch64_owned_stack import STUR, STURB
            candidates = _host_positions(p, (STUR, STURB))
            cursor = 0
            while index < p.ids._length:
                if candidates is not None:
                    cursor, stop = _host_copy_to_candidate(p, candidates, cursor, index, mode != 2 or changed)
                    if stop > index:
                        index = stop
                        continue
                a = p.rid(index)
                decision = decide(view, mode, a, p.rid(index + 1), p.rid(index + 2), compact_records)
                if decision[0] != 0:
                    if mode == 2 and not changed:
                        # Replay only at the first rewrite. A bounded block
                        # avoids both per-ID dispatch and a prefix-sized slice.
                        prior = 0
                        while prior < index:
                            count = min(1024, index - prior)
                            p.output.extend_from(p.ids, prior, count)
                            prior += count
                    dirty_start = len(p.output)
                    replacement = p.new_move(decision[1], decision[2], decision[3] != 0)
                    if replacement == -2:
                        raise EncodeError("owned stack decision disagrees with producer")
                    p.output.append(a)
                    if mode == 2:
                        p.output.append(p.rid(index + 1))
                    if replacement >= 0:
                        p.output.append(replacement)
                    if window_mask is not None:
                        window_mask.note_edit(dirty_start, len(p.output))
                    changed = True
                    index += decision[0]
                else:
                    if mode != 2 or changed:
                        p.output.append(a)
                    index += 1
            if not changed and _typed_span_length(fragments, span) == len(p.ids):
                result = fragments.new_fragment()
                fragments.extend_fragment(result, span)
                if transfer is not None:
                    transfer.revoke()
                return result
            if mode == 2 and not changed:
                # A damaged root count still rebuilds from the actual IDs.
                p.output.extend_from(p.ids, 0, len(p.ids))
            if not can_transfer:
                return p.finish()
            if window_mask is not None:
                window_mask.finish_edits(p.output, semantics.headers)
            pending = CompilerRecordSpanArena()
            pending.generation = old_owner.generation + 1
            result = pending.new_span()
            pending.append_ids(result, p.output, semantics is fragments.semantics)
        finally:
            p.close()
    except Exception:
        if transfer is not None:
            transfer.revoke()
        if pending is not None:
            try:
                pending.close()
            except Exception:
                pass
        raise
    # All original producer work and scratch cleanup succeeded. The private
    # carrier is consumed before publishing the new owner. Do not close old:
    # independent old-owner roots/cursors remain valid while anyone holds it.
    if transfer is not None:
        transfer.revoke()
    if pending is not None:
        fragments.spans = pending
    return result


def _owned_timer_is_canonical(phase_timing) -> bool:
    import sys
    from .indexed_phase_timing import ModulePhaseTiming
    # The dynamic host check is not part of the native compiler's execution.
    if sys.implementation.name == "pcc":
        return False
    if phase_timing is None:
        return True
    if type(phase_timing) is not ModulePhaseTiming:
        return False
    if type(phase_timing.failed) is not bool or type(phase_timing.module_name) is not str:
        return False
    from types import MethodType
    begin = phase_timing.begin_backend_finalize
    complete = phase_timing.complete_backend_finalize
    start = phase_timing.start
    if type(begin) is not MethodType or type(complete) is not MethodType or type(start) is not MethodType:
        return False
    return (begin.__func__ is ModulePhaseTiming.begin_backend_finalize
            and complete.__func__ is ModulePhaseTiming.complete_backend_finalize
            and start.__func__ is ModulePhaseTiming.start
            and begin.__self__ is phase_timing
            and complete.__self__ is phase_timing
            and start.__self__ is phase_timing)


def _run_owned_cset(fragments, semantics, span, window_mask: NecessaryWindowMask | None = None):
    from .self_backend_aarch64_owned_cset import CSET, decide
    if fragments.records._address != 0 or semantics.headers._address != 0 or semantics.tokens._address != 0:
        return _run(fragments, semantics, span, 12, window_mask=window_mask) if window_mask is not None else _run(fragments, semantics, span, 12)
    p = _Pass(fragments, semantics, span, window_mask) if window_mask is not None else _Pass(fragments, semantics, span)
    try:
        view = None
        if sys.implementation.name == "cpython":
            from .self_backend_aarch64_host_flat_sequence import flat_scalar_view
            view = flat_scalar_view(p)
        if view is None:
            view = (list(fragments.records._values), list(semantics.headers._values), list(semantics.tokens._values))
        index = 0
        changed = False
        candidates = _host_positions(p, (CSET,))
        cursor = 0
        while index < p.ids._length:
            if candidates is not None:
                cursor, stop = _host_copy_to_candidate(p, candidates, cursor, index, True)
                if stop > index:
                    index = stop
                    continue
            a = p.rid(index)
            b = p.rid(index + 1)
            decision = decide(view, a, b, p.rid(index + 2), p.rid(index + 3))
            if decision[0] != 0:
                dirty_start = len(p.output)
                symbol = CompilerInt4(decision[3], decision[4], decision[5], decision[6])
                p.output.append(a)
                p.output.append(b)
                replacement = p.new_branch(sem.OPCODE_NAMES[decision[2]], symbol, decision[1])
                if replacement >= 0:
                    p.output.append(replacement)
                if window_mask is not None:
                    window_mask.note_edit(dirty_start, len(p.output))
                changed = True
                index += decision[0]
            else:
                p.output.append(a)
                index += 1
        if not changed and _typed_span_length(fragments, span) == len(p.ids):
            return _typed_unchanged_span(fragments, span)
        return p.finish()
    finally:
        p.close()


def _run_owned_arith(fragments, semantics, span, window_mask: NecessaryWindowMask | None = None):
    from .self_backend_aarch64_owned_arith import MOV, decide
    if fragments.records._address != 0 or semantics.headers._address != 0 or semantics.tokens._address != 0:
        return _run(fragments, semantics, span, 8, window_mask=window_mask) if window_mask is not None else _run(fragments, semantics, span, 8)
    p = _Pass(fragments, semantics, span, window_mask) if window_mask is not None else _Pass(fragments, semantics, span)
    try:
        view = None
        if sys.implementation.name == "cpython":
            from .self_backend_aarch64_host_flat_sequence import flat_scalar_view
            view = flat_scalar_view(p)
        if view is None:
            view = (list(fragments.records._values), list(semantics.headers._values), list(semantics.tokens._values))
        index = 0
        changed = False
        candidates = _host_positions(p, (MOV,))
        cursor = 0
        while index < p.ids._length:
            if candidates is not None:
                cursor, stop = _host_copy_to_candidate(p, candidates, cursor, index, True)
                if stop > index:
                    index = stop
                    continue
            a = p.rid(index)
            b = p.rid(index + 1)
            decision = decide(view, a, b)
            if decision[0] >= 0 and not any(p.token_uses(token, decision[0]) for token in p.tokens(b)[2:]):
                dirty_start = len(p.output)
                replacement = p.changed_register(b, 1, decision[1], 5)
                if replacement >= 0:
                    p.output.append(replacement)
                if window_mask is not None:
                    window_mask.note_edit(dirty_start, len(p.output))
                changed = True
                index += 2
            else:
                p.output.append(a)
                index += 1
        if not changed and _typed_span_length(fragments, span) == len(p.ids):
            return _typed_unchanged_span(fragments, span)
        return p.finish()
    finally:
        p.close()


def _run_owned_zero_compare(fragments, semantics, span, window_mask: NecessaryWindowMask | None = None):
    from .self_backend_aarch64_owned_compare import MOVZ, decide
    if fragments.records._address != 0 or semantics.headers._address != 0 or semantics.tokens._address != 0:
        return _run(fragments, semantics, span, 5, window_mask=window_mask) if window_mask is not None else _run(fragments, semantics, span, 5)
    p = _Pass(fragments, semantics, span, window_mask) if window_mask is not None else _Pass(fragments, semantics, span)
    try:
        view = None
        if sys.implementation.name == "cpython":
            from .self_backend_aarch64_host_flat_sequence import flat_scalar_view
            view = flat_scalar_view(p)
        if view is None:
            view = (list(fragments.records._values), list(semantics.headers._values), list(semantics.tokens._values))
        index = 0
        changed = False
        candidates = _host_positions(p, (MOVZ,))
        cursor = 0
        while index < p.ids._length:
            if candidates is not None:
                cursor, stop = _host_copy_to_candidate(p, candidates, cursor, index, True)
                if stop > index:
                    index = stop
                    continue
            a = p.rid(index)
            decision = decide(view, a, p.rid(index + 1))
            if decision[0] >= 0 and p.dead(index + 2, decision[1]):
                dirty_start = len(p.output)
                lhs = decision[0]
                replacement = p.new("cmp", [_reg(lhs), CompilerInt4(sem.TOKEN_IMMEDIATE, 0, 10, sem.IMMEDIATE_HASH)], encode_emitted_compare_immediate_parts(_spelling(lhs), 0))
                if replacement >= 0:
                    p.output.append(replacement)
                if window_mask is not None:
                    window_mask.note_edit(dirty_start, len(p.output))
                changed = True
                index += 2
            else:
                p.output.append(a)
                index += 1
        if not changed and _typed_span_length(fragments, span) == len(p.ids):
            return _typed_unchanged_span(fragments, span)
        return p.finish()
    finally:
        p.close()


def _run_owned_zero_branch(fragments, semantics, span, window_mask: NecessaryWindowMask | None = None):
    from .self_backend_aarch64_owned_zero_branch import CBZ, MOVZ, decide
    if fragments.records._address != 0 or semantics.headers._address != 0 or semantics.tokens._address != 0:
        return _run(fragments, semantics, span, 11, window_mask=window_mask) if window_mask is not None else _run(fragments, semantics, span, 11)
    p = _Pass(fragments, semantics, span, window_mask) if window_mask is not None else _Pass(fragments, semantics, span)
    try:
        view = None
        if sys.implementation.name == "cpython":
            from .self_backend_aarch64_host_flat_sequence import flat_scalar_view
            view = flat_scalar_view(p)
        if view is None:
            view = (list(fragments.records._values), list(semantics.headers._values), list(semantics.tokens._values))
        index = 0
        changed = False
        candidates = _host_positions(p, (MOVZ,))
        cursor = 0
        while index < p.ids._length:
            if candidates is not None:
                cursor, stop = _host_copy_to_candidate(p, candidates, cursor, index, True)
                if stop > index:
                    index = stop
                    continue
            a = p.rid(index)
            decision = decide(view, a, p.rid(index + 1))
            if decision[0] >= 0:
                dirty_start = len(p.output)
                replacement = a
                if decision[0] == CBZ:
                    symbol = CompilerInt4(decision[1], decision[2], decision[3], decision[4])
                    replacement = p.new_branch("b", symbol)
                    p.output.append(a)
                if replacement >= 0:
                    p.output.append(replacement)
                if window_mask is not None:
                    window_mask.note_edit(dirty_start, len(p.output))
                changed = True
                index += 2
            else:
                p.output.append(a)
                index += 1
        if not changed and _typed_span_length(fragments, span) == len(p.ids):
            return _typed_unchanged_span(fragments, span)
        return p.finish()
    finally:
        p.close()


def _run_owned_store(fragments, semantics, span, mode, window_mask: NecessaryWindowMask | None = None):
    if fragments.records._address != 0 or semantics.headers._address != 0 or semantics.tokens._address != 0:
        return _run(fragments, semantics, span, mode, window_mask=window_mask) if window_mask is not None else _run(fragments, semantics, span, mode)
    return _run(fragments, semantics, span, mode, True, window_mask) if window_mask is not None else _run(fragments, semantics, span, mode, True)


def _run_owned_move_matchers(fragments, semantics, span, mode, window_mask: NecessaryWindowMask | None = None):
    if fragments.records._address != 0 or semantics.headers._address != 0 or semantics.tokens._address != 0:
        return _run(fragments, semantics, span, mode, window_mask=window_mask) if window_mask is not None else _run(fragments, semantics, span, mode)
    return _run(fragments, semantics, span, mode, True, window_mask) if window_mask is not None else _run(fragments, semantics, span, mode, True)


def _run_owned_sparse(fragments, semantics, span, mode, window_mask: NecessaryWindowMask | None = None):
    """Modes 9 and 13 on the host: evaluate only windows that can start a rewrite."""
    if fragments.records._address != 0 or semantics.headers._address != 0 or semantics.tokens._address != 0:
        return _run(fragments, semantics, span, mode, window_mask=window_mask) if window_mask is not None else _run(fragments, semantics, span, mode)
    return _run(fragments, semantics, span, mode, True, window_mask) if window_mask is not None else _run(fragments, semantics, span, mode, True)


if sys.implementation.name == "cpython":
    from .self_backend_aarch64_host_flat_sequence import register_flat_methods
    register_flat_methods(sys.modules[__name__], (
        "_run", "_run_owned_stack", "_run_owned_cset", "_run_owned_arith",
        "_run_owned_zero_compare", "_run_owned_zero_branch", "_host_positions",
        "_retire_owned_peephole_span", "_snapshot_unchanged_window_span",
        "_run_aarch64_typed_peepholes",
    ))
    register_flat_methods(_Pass, ("__init__", "finish", "close", "rid", "new", "new_move"))
