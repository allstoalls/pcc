"""Transient integer sequence views for producer-proven AArch64 passes.

Retained instruction provenance is exclusively in the aligned semantic arena.
This adapter does not decode machine words or parse/render instruction strings.
"""
from __future__ import annotations

import sys

_HOST_READSPAN_SCALAR = sys.implementation.name == "cpython"

from pcc.unsafe import int_to_ptr, load_i64

from .arm64_encode import EncodeError
from .self_backend_aarch64_fragments import (
    EMISSION_RECORD_LABEL, EMISSION_RECORD_MEMORY_PAIR_BARRIER,
    EMISSION_RECORD_EMPTY, EMISSION_RECORD_DIRECTIVE, AArch64EmissionFragments,
)
from .self_backend_aarch64_semantics import (
    FORM_CANONICAL, OPCODE_NAMES, append_semantic_instruction, semantic_opcode_id,
    AArch64InstructionSemantics,
)
from .self_backend_value_arena import CompilerInt2, CompilerInt4, CompilerIntArena


def _exact_host_headers(fragments, semantics, limit):
    """Borrow only immutable, already-validated host record-header lanes."""
    if not _HOST_READSPAN_SCALAR or limit <= 0:
        return None
    if (type(fragments) is not AArch64EmissionFragments
            or type(semantics) is not AArch64InstructionSemantics
            or semantics is not fragments.semantics or semantics.verify_each
            or semantics.complete_records < limit):
        return None
    headers = semantics.headers
    if (type(headers) is not CompilerIntArena or headers._address != 0
            or headers._length < limit * 4):
        return None
    if type(headers._values) is list:
        return headers._values
    if sys.implementation.name == "cpython":
        from .self_backend_aarch64_host_flat_sequence import is_packed_host_lane
        if is_packed_host_lane(headers._values):
            return headers._values
    return None


def _exact_native_headers(fragments, semantics, limit) -> bool:
    """Whether pre-pass opcode IDs can be read from native header storage.

    The compiled compiler keeps header lanes in malloc storage, so the host
    list above is never available to it. The same ownership proofs apply;
    readers fetch the arena address on every read because appends during a
    pass may move the storage.
    """
    if limit <= 0:
        return False
    if (type(fragments) is not AArch64EmissionFragments
            or type(semantics) is not AArch64InstructionSemantics
            or semantics is not fragments.semantics or semantics.verify_each
            or semantics.complete_records < limit):
        return False
    headers = semantics.headers
    return (type(headers) is CompilerIntArena and headers._address != 0
            and not headers._closed and headers._length >= limit * 4)


class TypedPassContext:
    # A context built without __init__ shares no decoded records.
    decoded_limit: int = 0
    host_headers = None
    native_headers: bool = False

    def __init__(self, fragments: AArch64EmissionFragments, semantics: AArch64InstructionSemantics):
        self.fragments: AArch64EmissionFragments = fragments
        self.semantics: AArch64InstructionSemantics = semantics
        # Producers validate every event and instruction when appending it;
        # the per-read structure checks below run under the debug switch.
        self.verify_each = bool(getattr(semantics, "verify_each", True))
        semantics.require_complete(fragments.records, len(fragments.symbol_names))
        self.replacements = fragments.new_fragment()
        # Records below this ID existed when the pass began. A pass only
        # appends records and rolls back only its own failed appends, so the
        # decoded view of these IDs (opcode, local label, branch, boundary)
        # never changes. The fragments keep it across the ~25 passes, each
        # of which sweeps every record. Off for another semantics owner and
        # under the per-read debug validation.
        shared = semantics is fragments.semantics and not self.verify_each
        self.decoded_limit: int = fragments.records._length // 4 if shared else 0
        self.host_headers = _exact_host_headers(fragments, semantics, self.decoded_limit)
        self.native_headers = (self.host_headers is None
                               and _exact_native_headers(fragments, semantics, self.decoded_limit))
        self.opcodes: dict = fragments.decoded_opcodes
        self.local_labels: dict = fragments.decoded_local_labels
        self.branches: dict = fragments.decoded_branches
        self.boundaries: dict = fragments.decoded_boundaries

    def record(self, record_id: int) -> CompilerInt4:
        if record_id < 0 or record_id >= self.fragments.records._length // 4:
            raise EncodeError("AArch64 typed pass record ID is invalid")
        record: CompilerInt4 = self.fragments.records.get4_unchecked(record_id)
        if not self.verify_each:
            return record
        if record.second == EMISSION_RECORD_LABEL:
            self.symbol(record.first)
            if record.third != 0 or record.fourth != -1:
                raise EncodeError("AArch64 typed pass label event is invalid")
        elif record.second == EMISSION_RECORD_MEMORY_PAIR_BARRIER:
            if record.first not in (0, 1) or record.third != 0 or record.fourth != -1:
                raise EncodeError("AArch64 typed pass barrier event is invalid")
        elif record.second == EMISSION_RECORD_EMPTY:
            if record.first != 0 or record.third != 0 or record.fourth != -1:
                raise EncodeError("AArch64 typed pass empty event is invalid")
        elif record.second == EMISSION_RECORD_DIRECTIVE:
            if not 1 <= record.first <= 11:
                raise EncodeError("AArch64 typed pass directive event is unknown")
            if record.fourth != -1:
                self.symbol(record.fourth)
        elif record.second < 0:
            raise EncodeError("AArch64 typed pass event family is unknown")
        return record

    def opcode(self, record_id):
        if 0 <= record_id < self.decoded_limit:
            if self.host_headers is not None:
                return OPCODE_NAMES[self.host_headers[record_id * 4]]
            if self.native_headers:
                # Event headers are zero and OPCODE_NAMES[0] is "", as in
                # _decode_opcode; no per-record cache entry is created.
                return OPCODE_NAMES[load_i64(int_to_ptr(self.semantics.headers._address), record_id * 32)]
            cache = self.opcodes
            if record_id in cache:
                return cache[record_id]
            decoded = self._decode_opcode(record_id)
            cache[record_id] = decoded
            return decoded
        return self._decode_opcode(record_id)

    def _decode_opcode(self, record_id):
        record: CompilerInt4 = self.record(record_id)
        if record.second < 0:
            return ""
        names = OPCODE_NAMES
        header: CompilerInt4 = self.semantics.require_header(record_id)
        return names[header.first]

    def operands(self, record_id):
        record: CompilerInt4 = self.record(record_id)
        if record.second < 0:
            return []
        header: CompilerInt4 = self.semantics.require_header(record_id)
        tokens = []
        for index in range(header.fourth):
            token: CompilerInt4 = self.semantics.tokens.get4_unchecked(header.third + index)
            tokens.append((token.first, token.second, token.third, token.fourth))
        return tokens

    def symbol(self, symbol_id):
        if symbol_id < 0 or symbol_id >= len(self.fragments.symbol_names):
            raise EncodeError("AArch64 typed pass symbol ID is invalid")
        return self.fragments.symbol_names[symbol_id]

    def label(self, record_id):
        if 0 <= record_id < self.decoded_limit and (self.native_headers or self.host_headers is not None):
            records = self.fragments.records
            if records.get_unchecked(record_id * 4 + 1) != EMISSION_RECORD_LABEL:
                return None
            symbol_id = records.get_unchecked(record_id * 4)
            self.symbol(symbol_id)
            return symbol_id
        record: CompilerInt4 = self.record(record_id)
        if record.second == EMISSION_RECORD_LABEL:
            self.symbol(record.first)
            return record.first
        return None

    def is_empty(self, record_id):
        record: CompilerInt4 = self.record(record_id)
        return record.second == EMISSION_RECORD_EMPTY

    def is_directive(self, record_id):
        record: CompilerInt4 = self.record(record_id)
        return record.second in (EMISSION_RECORD_DIRECTIVE, EMISSION_RECORD_MEMORY_PAIR_BARRIER)

    def directive_kind(self, record_id):
        record: CompilerInt4 = self.record(record_id)
        return record.first if record.second == EMISSION_RECORD_DIRECTIVE else 0

    def memory_pair_barrier(self, record_id):
        record: CompilerInt4 = self.record(record_id)
        if record.second == EMISSION_RECORD_MEMORY_PAIR_BARRIER:
            if record.first not in (0, 1):
                raise EncodeError("AArch64 typed pass barrier is invalid")
            return record.first == 1
        return None

    def emit(self, opcode, operands):
        # The shared encoder consumes selected operands directly. Publication
        # is transactional and occurs only after encoding succeeds.
        from .self_backend_aarch64_semantic_encode import encode_semantic_instruction
        tokens = [CompilerInt4(token[0], token[1], token[2], token[3]) for token in operands]
        opcode_id = semantic_opcode_id(opcode)
        encoded = encode_semantic_instruction(opcode_id, tokens)
        return append_semantic_instruction(
            self.fragments, self.semantics, self.replacements, encoded,
            opcode_id, FORM_CANONICAL, tokens,
        )

    def validate_span(self, span):
        if self.native_headers and not self.verify_each:
            self.fragments._require_open()
            spans = self.fragments.spans
            bounds: CompilerInt2 = spans.single_run_bounds(span)
            if bounds.first >= 0 and spans.runs._address != 0:
                # No callback or allocation while the native run is borrowed.
                # Validation alone needs neither a second arena nor boxed IDs.
                runs = spans.runs
                base = int_to_ptr(runs._address)
                index: int = bounds.first
                limit: int = self.fragments.records._length // 4
                while index < bounds.second:
                    record_id: int = load_i64(base, index * 8)
                    if record_id < 0 or record_id >= limit:
                        raise EncodeError("AArch64 typed pass record ID is invalid")
                    index += 1
                return
        self.read_span(span)

    def read_span(self, span):
        if sys.implementation.name == "cpython":
            from .self_backend_aarch64_host_flat_sequence import flat_read_span
            flat = flat_read_span(self, span)
            if flat is not None:
                return flat
        if self.native_headers and not self.verify_each:
            self.fragments._require_open()
            spans = self.fragments.spans
            bounds: CompilerInt2 = spans.single_run_bounds(span)
            if bounds.first >= 0 and spans.runs._address != 0:
                # Keep an independent list for passes that append replacements.
                # Read the original run directly instead of copying it first.
                runs = spans.runs
                records = []
                index = bounds.first
                limit = self.fragments.records._length // 4
                while index < bounds.second:
                    record_id = runs.get_unchecked(index)
                    if record_id < 0 or record_id >= limit:
                        raise EncodeError("AArch64 typed pass record ID is invalid")
                    records.append(record_id)
                    index += 1
                return records
        # One bulk span copy; every record is still validated by record().
        ids = CompilerIntArena()
        try:
            if _HOST_READSPAN_SCALAR:
                direct = _copy_exact_host_span_slice(self, span, ids)
                if direct is not None:
                    return direct
            self.fragments.copy_record_ids(span, ids)
            limit = self.fragments.records._length // 4
            # The host oracle has already bulk-copied the span into a fresh
            # private exact list. Keep bounds checks in the same order, but
            # avoid one arena getter and while-loop counter per event.
            # Do not borrow the list: close() clears it.
            if (not self.verify_each and ids._address == 0
                    and type(ids._values) is list
                    and type(self.fragments) is AArch64EmissionFragments):
                records = ids._values[:ids._length]
                for record_id in records:
                    if record_id < 0 or record_id >= limit:
                        raise EncodeError("AArch64 typed pass record ID is invalid")
                return records
            records = []
            index = 0
            while index < ids._length:
                record_id = ids.get_unchecked(index)
                if self.verify_each:
                    self.record(record_id)
                elif record_id < 0 or record_id >= limit:
                    # record()'s check; producers validated the content.
                    raise EncodeError("AArch64 typed pass record ID is invalid")
                records.append(record_id)
                index += 1
            return records
        finally:
            ids.close()

    def write_span(self, records):
        if sys.implementation.name == "cpython":
            from .self_backend_aarch64_host_flat_sequence import flat_write_span
            flat = flat_write_span(self, records)
            if flat is not None:
                return flat
        # The captured output becomes one run node, never a node per record.
        span = self.fragments.new_fragment()
        self.fragments.spans.append_id_list(span, records)
        return span


# Capture canonical host method identities before public callers can install
# observers. Native pcc skips this import and the guarded route above.
if _HOST_READSPAN_SCALAR:
    from .self_backend_aarch64_host_readspan import _copy_exact_host_span_slice


if sys.implementation.name == "cpython":
    from .self_backend_aarch64_host_flat_sequence import register_flat_methods
    register_flat_methods(TypedPassContext, ("__init__", "read_span", "write_span", "validate_span", "record", "emit"))
