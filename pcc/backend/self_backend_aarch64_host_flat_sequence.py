"""Private CPython single-owner typed AArch64 stream.

The native compiler and public span API retain their canonical persistent
span route. Only the fresh, callback-stable production sink can issue this
host permission. Instruction words, semantic headers and tokens stay in
their existing append-only owner; a flat list is the sole live event order.
"""

from __future__ import annotations

import sys

# No host list/cache machinery is initialized or exported by pcc1.
if sys.implementation.name == "cpython":

    import re
    from array import array
    from heapq import merge

    from . import BackendUnavailable
    from .arm64_encode import EncodeError
    from . import self_backend_value_arena as _arena_module
    from . import self_backend_aarch64_semantics as _semantic_module
    from .self_backend_value_arena import CompilerInt4, CompilerIntArena, CompilerRecordSpanArena
    from .self_backend_aarch64_semantics import (
        AArch64InstructionSemantics,
        OPCODE_NAMES, FORM_CANONICAL, TOKEN_SYMBOL,
    )

    _CANONICAL_METHODS = []

    def register_flat_methods(owner, names):
        # Invoke only from the source owner's module initialization. An observer
        # that replaces any registered method cannot obtain a private flat owner.
        for name in names:
            _CANONICAL_METHODS.append((owner, name, getattr(owner, name)))

    def flat_methods_stable():
        return all(
            getattr(owner, name, None) is original
            for owner, name, original in _CANONICAL_METHODS
        )

    class PackedHostLane(array):
        """Host-private signed64 lane storage with the arena's clear contract."""

        def clear(self):
            del self[:]

    def is_packed_host_lane(values):
        return (type(values) is PackedHostLane
                and values.typecode == "q" and values.itemsize == 8)

    # The packed validator bypasses record projection, so keep the exact
    # callback authority of its scalar lane and boxed record constructor too.
    _CANONICAL_PACKED_LANE = PackedHostLane
    _CANONICAL_INT4 = CompilerInt4
    register_flat_methods(sys.modules[__name__], ("is_packed_host_lane",))
    register_flat_methods(PackedHostLane, ("__getitem__", "__len__", "typecode", "itemsize"))
    register_flat_methods(CompilerInt4, ("__new__", "__init__", "__getattribute__"))
    register_flat_methods(_arena_module, ("CompilerInt4",))

    # The slot descriptors of the record, or nothing when it has a dict.
    _INT4_FIELDS = tuple((name, getattr(CompilerInt4, name, None)) for name in
                         ("first", "second", "third", "fourth"))

    def _record_field_callbacks_stable(owner: object) -> bool:
        return (getattr(owner, "__getattr__", None) is None
                and all(getattr(owner, name, None) is field for name, field in _INT4_FIELDS))

    def _packed_projection_stable():
        return (PackedHostLane is _CANONICAL_PACKED_LANE
                and _record_field_callbacks_stable(_CANONICAL_INT4)
                and _semantic_module.OPCODE_NAMES is OPCODE_NAMES
                and _semantic_module.FORM_CANONICAL == FORM_CANONICAL
                and _semantic_module.TOKEN_SYMBOL == TOKEN_SYMBOL
                and flat_methods_stable())

    def require_complete_packed_host(semantics, records, symbol_count, first_record, record_count):
        # Require the exact canonical packed lane storage; public, debug,
        # closed, malformed/custom or callback-observed lanes retain the
        # checked projection. Validate the complete new suffix, not a cache.
        if (type(semantics) is not AArch64InstructionSemantics or semantics.verify_each
                or type(symbol_count) is not int or type(first_record) is not int
                or first_record < 0 or first_record > record_count
                or not _packed_projection_stable()):
            return False
        for arena in (records, semantics.headers, semantics.tokens):
            if (type(arena) is not CompilerIntArena or arena._address != 0
                    or arena._closed or not is_packed_host_lane(arena._values)
                    or arena._length != len(arena._values)):
                return False
        encoded = records._values
        headers = semantics.headers._values
        tokens = semantics.tokens._values
        token_count = semantics.tokens._length // 4
        first = first_record * 4
        end = record_count * 4
        for i in range(first, end, 4):
            opcode, form, token_first, count = headers[i], headers[i+1], headers[i+2], headers[i+3]
            if encoded[i+1] >= 0:
                if opcode <= 0 or opcode >= len(OPCODE_NAMES) or form != FORM_CANONICAL:
                    raise EncodeError("AArch64 instruction provenance is unproven")
                if token_first < 0 or count < 0 or token_first + count > token_count:
                    raise EncodeError("AArch64 semantic operand span is invalid")
                for pos in range(token_first * 4, (token_first + count) * 4, 4):
                    if tokens[pos] == TOKEN_SYMBOL and tokens[pos+1] >= symbol_count:
                        raise EncodeError("AArch64 semantic symbol ID is invalid")
            elif opcode != 0 or form != 0 or token_first != 0 or count != 0:
                raise EncodeError("AArch64 event record has instruction provenance")
        semantics.complete_records = record_count
        semantics.complete_symbols = symbol_count
        return True

    def begin_private_module_ids(sink):
        from .self_backend_aarch64_fragments import AArch64EmissionFragments
        from .self_backend_aarch64_darwin import _NativeAArch64Emission
        from .self_backend_aarch64_typed_peepholes import _SpanOwnerTransfer
        f = sink.fragments
        p = sink._span_owner_transfer
        if (type(sink) is not _NativeAArch64Emission or not sink.collecting_optimized
                or not sink._owned_stack_windows or not sink._owns_window_mask
                or type(p) is not _SpanOwnerTransfer or not p.valid or not p.flat_sequence
                or p.owner is not f.spans or not _packed_projection_stable()
                or type(f) is not AArch64EmissionFragments or f.closed
                or type(f.semantics) is not AArch64InstructionSemantics or f.semantics.verify_each
                or f.records._length != 0 or f.semantics.headers._length != 0
                or f.semantics.tokens._length != 0 or sink.direct_index != 0
                or sink.direct_records._length != 0 or getattr(f, "_private_module_ids", None) is not None
                or type(f.spans) is not CompilerRecordSpanArena
                or f.spans.length(sink.module_span) != 0):
            return False
        for a in (f.records, f.semantics.headers, f.semantics.tokens):
            if (type(a) is not CompilerIntArena or a._address != 0 or a._closed
                    or not is_packed_host_lane(a._values) or len(a._values) != 0):
                return False
        f._private_module_span = sink.module_span
        f._private_module_ids = []
        return True

    def _same_host_object(left: object, right: object) -> bool:
        return left is right

    def append_private_module_record(fragments, record):
        # Same transaction as _append_record, with the validated private ID
        # tape standing in for the one empty module root until its commit.
        old_records = fragments.records._length
        record_id = old_records // 4
        added_header = False
        semantics = fragments.semantics
        if semantics is not None:
            if semantics.headers._length == old_records:
                semantics.append_unproven()
                added_header = True
            elif semantics.headers._length != old_records + 4:
                raise EncodeError("AArch64 provenance record IDs do not match encoded records")
        try:
            fragments.records.append4(record.first, record.second, record.third, record.fourth)
            fragments._private_module_ids.append(record_id)
        except Exception:
            fragments.records.truncate(old_records)
            if semantics is not None and added_header:
                semantics.headers.truncate(old_records)
            raise

    def publish_private_module_fragment(sink, fragment):
        from .self_backend_aarch64_fragments import EMISSION_RECORD_MEMORY_PAIR_BARRIER
        from .self_backend_aarch64_darwin import advance_aarch64_memory_pair_barrier
        f = sink.fragments
        f.start_cursor(fragment)
        record_id = f.next_record_id()
        selected = []
        while record_id >= 0:
            if record_id >= len(f.records) // 4:
                raise BackendUnavailable("emission fragment record ID is invalid")
            record = f.records.get4_unchecked(record_id)
            if record.second == EMISSION_RECORD_MEMORY_PAIR_BARRIER:
                sink.barrier_depth = advance_aarch64_memory_pair_barrier(sink.barrier_depth, record.first == 1)
            selected.append(record_id)
            record_id = f.next_record_id()
        f._private_module_ids.extend(selected)

    def commit_private_module_ids(sink):
        f = sink.fragments
        ids = getattr(f, "_private_module_ids", None)
        if ids is None:
            return
        p = sink._span_owner_transfer
        if (not _same_host_object(f._private_module_span, sink.module_span) or type(ids) is not list
                or p is None or not p.valid or p.owner is not f.spans
                or f.spans.length(sink.module_span) != 0 or not _packed_projection_stable()):
            raise BackendUnavailable("private module ID owner changed")
        if (sink.direct_index != 0 or sink.direct_records._length != 0
                or sink.direct_semantics.headers._length != 0):
            raise BackendUnavailable("private module IDs have pending direct records")
        f.spans.append_id_list(sink.module_span, ids)
        f._private_module_ids = None
        f._private_module_span = None

    def install_private_fragment_bulk(fragments_class, semantics_class):
        # Install only in CPython's existing module-initialization guard. PCC1
        # keeps its original methods, including hot record appends, without a
        # runtime implementation-name test in those methods.
        original_append = fragments_class._append_record
        original_append_id = fragments_class.append_existing_record_id
        original_reset = fragments_class.reset
        original_close = fragments_class.close
        original_complete = semantics_class.require_complete

        def append_record(self, fragment, record):
            if (type(self) is fragments_class and getattr(self, "_private_module_ids", None) is not None
                    and _same_host_object(fragment, self._private_module_span)):
                self._require_open()
                append_private_module_record(self, record)
                return
            original_append(self, fragment, record)


        def append_existing_record_id(self, fragment, record_id):
            if (type(self) is fragments_class and getattr(self, "_private_module_ids", None) is not None
                    and _same_host_object(fragment, self._private_module_span)):
                self._require_open()
                if record_id < 0 or record_id >= self.records._length // 4:
                    raise EncodeError("emission fragment record ID is invalid")
                self._private_module_ids.append(record_id)
                return
            original_append_id(self, fragment, record_id)


        def reset(self):
            if getattr(self, "_private_module_ids", None) is not None:
                self._require_open()
                raise RuntimeError("private module capture is active")
            original_reset(self)

        def close(self):
            try:
                original_close(self)
            finally:
                if getattr(self, "_private_module_ids", None) is not None:
                    self._private_module_ids = None
                    self._private_module_span = None

        def require_complete(self, records, symbol_count):
            if (type(self) is not semantics_class or self.verify_each
                    or type(symbol_count) is not int
                    or type(self.complete_records) is not int or type(self.complete_symbols) is not int
                    or type(self.tokens) is not CompilerIntArena
                    or type(self.tokens._values) is not _CANONICAL_PACKED_LANE
                    or not _packed_projection_stable()):
                return original_complete(self, records, symbol_count)
            for arena in (records, self.headers, self.tokens):
                if (type(arena) is not CompilerIntArena or arena._address != 0
                        or arena._closed or type(arena._values) is not _CANONICAL_PACKED_LANE
                        or type(arena._length) is not int):
                    return original_complete(self, records, symbol_count)
            if self.closed:
                raise RuntimeError("AArch64 instruction semantics are closed")
            if (len(records) % 4 or len(self.tokens) % 4
                    or len(self.headers) != len(records) or symbol_count < 0):
                raise EncodeError("AArch64 provenance record IDs do not match encoded records")
            record_count = len(records) // 4
            record_id = 0
            if self.complete_records <= record_count and symbol_count >= self.complete_symbols:
                record_id = self.complete_records
            if require_complete_packed_host(self, records, symbol_count, record_id, record_count):
                return
            return original_complete(self, records, symbol_count)

        # Register the installed methods as canonical at the caller, after
        # installation. Observers replacing any checked callback revoke the
        # fast route, just as with the other flat-owner paths.
        fragments_class._append_record = append_record
        fragments_class.append_existing_record_id = append_existing_record_id
        fragments_class.reset = reset
        fragments_class.close = close
        semantics_class.require_complete = require_complete

    def install_private_sink_bulk(sink_class):
        original_finish = sink_class.finish_optimized_instructions
        original_publish = sink_class.publish_fragment

        def finish(self, metadata_labels, cold_fallthrough_edges, phase_timing=None):
            commit_private_module_ids(self)
            return original_finish(self, metadata_labels, cold_fallthrough_edges, phase_timing)

        def publish(self, fragment):
            if self.collecting_optimized and getattr(self.fragments, "_private_module_ids", None) is not None:
                publish_private_module_fragment(self, fragment)
                return
            return original_publish(self, fragment)

        sink_class.finish_optimized_instructions = finish
        sink_class.publish_fragment = publish

    def initialize_private_packed_lanes(fragments):
        # Only the fresh source-owned factory invokes this. Empty lists have
        # no materialized values or aliases; all three backings are allocated
        # before publication. Failed allocation leaves every owner unchanged.
        from .self_backend_aarch64_fragments import AArch64EmissionFragments
        if (type(fragments) is not AArch64EmissionFragments
                or fragments.closed or not flat_methods_stable()):
            return False
        semantics = fragments.semantics
        if (type(semantics) is not AArch64InstructionSemantics
                or semantics.closed or semantics.verify_each):
            return False
        owners = (fragments.records, semantics.headers, semantics.tokens)
        for a in owners:
            if (type(a) is not CompilerIntArena or a._address != 0
                    or a._closed or type(a._values) is not list
                    or a._length != 0 or a._values):
                return False
        try:
            packed = [PackedHostLane("q") for _ in owners]
        except MemoryError:
            return False
        if not all(is_packed_host_lane(a) for a in packed):
            return False
        for owner, values in zip(owners, packed):
            owner._values = values
        return True

    class FlatReference:
        def __init__(self, owner, revision, generation, record_limit, ids, checked):
            self.owner = owner
            self.revision = revision
            self.generation = generation
            self.record_limit = record_limit
            self.ids = ids
            self.checked = checked

        @property
        def length(self):
            return len(self.ids)

    def borrow_ids(ids):
        if type(ids) is not list:
            raise EncodeError("flat borrowed IDs not exact list")
        a = CompilerIntArena()
        if a._address != 0:
            a.close()
            raise EncodeError("flat owner requires host scalar arena")
        a._values = ids
        a._length = len(ids)
        return a

    def detach_and_close(a):
        if type(a) is not CompilerIntArena or a._address != 0:
            raise EncodeError("flat borrowed arena not exact host")
        a._values = []
        a._length = 0
        a.close()

    class FlatSequenceOwner:
        def __init__(self, fragments, semantics, span):
            from .self_backend_aarch64_fragments import AArch64EmissionFragments

            if (
                type(fragments) is not AArch64EmissionFragments
                or type(semantics) is not AArch64InstructionSemantics
                or semantics is not fragments.semantics
                or semantics.verify_each
                or fragments.closed
                or semantics.closed
            ):
                raise EncodeError(
                    "flat sequence requires exact private validated owner"
                )
            for a in (fragments.records, semantics.headers, semantics.tokens):
                if (
                    type(a) is not CompilerIntArena
                    or a._address != 0
                    or (type(a._values) is not list and not is_packed_host_lane(a._values))
                    or a._length != len(a._values)
                ):
                    raise EncodeError("flat sequence requires exact host scalar lanes")
            self.fragments = fragments
            self.semantics = semantics
            self.span_owner = fragments.spans
            self.generation = self.span_owner.generation
            self.revision = 0
            self.closed = False
            self.sealed = None
            self.records = fragments.records
            self.headers = semantics.headers
            self.tokens = semantics.tokens
            semantics.require_complete(self.records, len(fragments.symbol_names))
            a = CompilerIntArena()
            try:
                fragments.copy_record_ids(span, a)
                if len(a) != self.span_owner.length(span) or a._address != 0:
                    raise EncodeError("flat initial span mismatch")
                ids = a._values
                self._validate_ids(ids, semantics.complete_records)
                self.current = FlatReference(
                    self,
                    0,
                    self.generation,
                    semantics.complete_records,
                    ids,
                    self.span_owner.is_checked_run(span),
                )
                a._values = []
                a._length = 0
            finally:
                a.close()
            self.cache = FlatOwnerCache()

        @staticmethod
        def _validate_ids(ids, limit):
            # Exact host arena producer gives integer scalars. Every ID is
            # independently bounded before a new sequence becomes visible.
            if type(ids) is not list or (ids and (min(ids) < 0 or max(ids) >= limit)):
                raise EncodeError("flat record ID out of range")

        def _require(self, s):
            if (
                self.closed
                or self.sealed is not None
                or self.current is not s
                or type(s) is not FlatReference
                or s.owner is not self
                or s.revision != self.revision
                or s.generation != self.generation
                or self.fragments.closed
                or self.semantics.closed
                or self.fragments.semantics is not self.semantics
                or self.fragments.records is not self.records
                or self.semantics.headers is not self.headers
                or self.semantics.tokens is not self.tokens
                or self.fragments.spans is not self.span_owner
                or self.span_owner.closed
                or self.span_owner.generation != self.generation
                or self.records._length // 4 < s.record_limit
            ):
                raise EncodeError("stale flat sequence reference")

        def iter_ids(self, s):
            self._require(s)
            return iter(s.ids)

        def publish(self, s, ids, checked):
            self._require(s)
            self.semantics.require_complete(
                self.records, len(self.fragments.symbol_names)
            )
            limit = self.semantics.complete_records
            if ids is not s.ids:
                self._validate_ids(ids, limit)
            # A no-change logical phase still issues a new ref, but shares exact
            # list; cache may rebind without another full projection.
            if ids is not s.ids and ids == s.ids:
                ids = s.ids
            next_revision = self.revision + 1
            new = FlatReference(
                self, next_revision, self.generation, limit, ids, checked
            )
            self.current = new
            self.revision = next_revision
            return new

        def alias(self, s):
            return self.publish(s, s.ids, s.checked)

        def retire(self, s):
            self._require(s)
            old = self.span_owner
            if (
                type(old) is not CompilerRecordSpanArena
                or old.generation < 1
                or old.generation >= 0x7FFFFFFF
            ):
                raise EncodeError("flat staging owner cannot retire")
            for a in (old.nodes, old.spans, old.runs, self.records):
                if (
                    type(a) is not CompilerIntArena
                    or a._address != 0
                    or a._closed
                    or (type(a._values) is not list
                        and not (a is self.records and is_packed_host_lane(a._values)))
                    or a._length != len(a._values)
                ):
                    raise EncodeError("flat staging arena invalid")
            pending = CompilerRecordSpanArena()
            try:
                pending.generation = old.generation + 1
                new = FlatReference(
                    self,
                    self.revision + 1,
                    pending.generation,
                    s.record_limit,
                    s.ids,
                    s.checked,
                )
            except Exception:
                pending.close()
                raise
            # Current sequence payload is not in old staging arena. No copying
            # and no closing a prior independently referenced canonical owner.
            self.fragments.spans = pending
            self.span_owner = pending
            self.generation = pending.generation
            self.revision += 1
            self.current = new
            return new

        def seal_publication(self, s):
            self._require(s)
            self.semantics.require_complete(
                self.records, len(self.fragments.symbol_names)
            )
            self.sealed = (s, self.records, self.records._length)

        def require_publication(self, s):
            if (
                self.closed
                or self.sealed is None
                or self.sealed[0] is not s
                or self.current is not s
                or self.fragments.closed
                or self.fragments.records is not self.sealed[1]
                or self.records._length != self.sealed[2]
                or self.fragments.spans is not self.span_owner
                or self.span_owner.closed
                or self.span_owner.generation != self.generation
            ):
                raise EncodeError("stale sealed flat publication")

        def publication_ids(self, s):
            self.require_publication(s)
            return iter(s.ids)

        def close(self):
            self.cache.invalidate()
            self.closed = True
            self.current = None
            self.sealed = None

    def flat_stack(owner, s, cache, mode, window_mask):
        from .self_backend_aarch64_owned_stack import decide, STUR, STURB
        from .self_backend_aarch64_typed_peepholes import _Pass

        class _MoveProducer:
            new = _Pass.new
            new_move = _Pass.new_move

            def __init__(self, f, sem):
                self.fragments = f
                self.semantics = sem
                self.result = f.new_fragment()

        owner._require(s)
        f = owner.fragments
        sem = owner.semantics
        ids = s.ids
        cache.bind(owner, s, ids)
        if window_mask is not None and not window_mask.ready:
            from .self_backend_aarch64_fragments import (
                EMISSION_RECORD_LABEL,
                EMISSION_RECORD_EMPTY,
                EMISSION_RECORD_DIRECTIVE,
                EMISSION_RECORD_MEMORY_PAIR_BARRIER,
            )

            for family in set(f.records._values[1::4]):
                if family < 0 and family not in (
                    EMISSION_RECORD_LABEL,
                    EMISSION_RECORD_EMPTY,
                    EMISSION_RECORD_DIRECTIVE,
                    EMISSION_RECORD_MEMORY_PAIR_BARRIER,
                ):
                    window_mask.revoke()
            window_mask.observe_host_initial(cache.sequence())
        view = (f.records._values, sem.headers._values, sem.tokens._values)
        producer = _MoveProducer(f, sem)
        out = []
        cursor = 0
        edits = 0
        n = len(ids)
        for pos in cache.positions((STUR, STURB)):
            if pos < cursor:
                continue
            a = ids[pos]
            b = ids[pos + 1] if pos + 1 < n else -1
            c = ids[pos + 2] if pos + 2 < n else -1
            if max(a, b, c) >= s.record_limit:
                raise EncodeError("flat matcher crossed input prefix")
            decision = decide(view, mode, a, b, c, False)
            if decision[0]:
                out.extend(ids[cursor:pos])
                dirty = len(out)
                replacement = producer.new_move(
                    decision[1], decision[2], decision[3] != 0
                )
                if replacement == -2:
                    raise EncodeError("owned stack decision disagrees with producer")
                out.append(a)
                if mode == 2:
                    out.append(b)
                if replacement >= 0:
                    out.append(replacement)
                if window_mask is not None:
                    window_mask.note_edit(dirty, len(out))
                cursor = pos + decision[0]
                edits += 1
        if not edits:
            return owner.alias(s), 0
        out.extend(ids[cursor:])
        if window_mask is not None:
            a = borrow_ids(out)
            try:
                window_mask.finish_edits(a, sem.headers)
            finally:
                detach_and_close(a)
        return owner.publish(s, out, True), edits

    _PATTERNS = {}

    class FlatOwnerCache:
        def __init__(self):
            self.stream = None
            self.snapshot = None
            self.ids = None
            self.codes = None
            self.owner = None
            self.record_codes = bytearray()
            self.record_flags = None
            self.flags = None
            self.candidates_cache = {}

        def _sync_owner(self, stream):
            owner = stream.fragments.records
            if self.owner is not owner:
                self.owner = owner
                self.record_codes.clear()
                self.record_flags = None
            n = stream.current.record_limit
            if len(self.record_codes) > n:
                raise EncodeError("flat opcode owner regressed")
            if len(self.record_codes) < n:
                h = stream.semantics.headers._values
                self.record_codes.extend(
                    x if x < 254 else 255
                    for x in h[len(self.record_codes) * 4 : n * 4 : 4]
                )

        def bind(self, stream, snapshot, owned_ids=None):
            stream._require(snapshot)
            if self.stream is stream and self.snapshot is snapshot:
                if owned_ids is not None and owned_ids is not self.ids:
                    raise EncodeError("flat snapshot already bound")
                return self.ids
            self._sync_owner(stream)
            ids = list(stream.iter_ids(snapshot)) if owned_ids is None else owned_ids
            if self.stream is stream and ids is self.ids:
                # Immutable live IDs unchanged across logical alias/retirement.
                self.snapshot = snapshot
                return ids
            if type(ids) is not list or len(ids) != snapshot.length:
                raise EncodeError("flat ID owner is invalid")
            self.stream = stream
            self.snapshot = snapshot
            self.ids = ids
            self.codes = None
            self.flags = None
            self.candidates_cache.clear()
            return ids

        def _require(self):
            if self.stream is None or self.snapshot is None:
                raise EncodeError("flat cache not bound")
            self.stream._require(self.snapshot)

        def sequence(self):
            self._require()
            if self.codes is None:
                self.codes = bytes(map(self.record_codes.__getitem__, self.ids))
            return self.codes

        def opcode_at(self, pos):
            code = self.sequence()[pos]
            if code == 255:
                return self.stream.semantics.headers._values[self.ids[pos] * 4]
            return code

        def positions(self, opcodes):
            self._require()
            key = tuple(sorted(set(opcodes)))
            if any(type(x) is not int or not 0 <= x < len(OPCODE_NAMES) for x in key):
                raise EncodeError("unsupported flat opcode")
            if not key:
                return []
            prior = self.candidates_cache.get(key)
            if prior is not None:
                return prior
            selected = frozenset(key)
            low = tuple(x for x in key if x < 254)
            high = any(x >= 254 for x in key)
            encoded = low + ((255,) if high else ())
            rule = _PATTERNS.get(encoded)
            if rule is None:
                rule = re.compile(
                    b"[" + b"".join(re.escape(bytes((x,))) for x in encoded) + b"]"
                )
                _PATTERNS[encoded] = rule
            sequence = self.sequence()
            headers = self.stream.semantics.headers._values
            positions = []
            for m in rule.finditer(sequence):
                pos = m.start()
                if sequence[pos] != 255 or headers[self.ids[pos] * 4] in selected:
                    positions.append(pos)
            # Bound retained large event/branch lists to avoid unbounded cache cost.
            if len(self.candidates_cache) >= 2:
                self.candidates_cache.clear()
            self.candidates_cache[key] = positions
            return positions

        def event_flags(self):
            from .self_backend_aarch64_fragments import (
                EMISSION_RECORD_MEMORY_PAIR_BARRIER,
                EMISSION_RECORD_EMPTY,
            )
            from .self_backend_aarch64_typed_cfg import _NOP_WORD

            self._require()
            if self.flags is not None:
                return self.flags
            n = self.snapshot.record_limit
            raw = self.stream.fragments.records._values
            if self.record_flags is None:
                self.record_flags = bytearray()
            prev = len(self.record_flags)
            if prev > n:
                raise EncodeError("flat event owner regressed")
            self.record_flags.extend(
                (
                    1
                    if family == EMISSION_RECORD_MEMORY_PAIR_BARRIER
                    else 2 if family == EMISSION_RECORD_EMPTY else 0
                )
                | (4 if family >= 0 and word == _NOP_WORD else 0)
                for word, family in zip(
                    raw[prev * 4 : n * 4 : 4], raw[prev * 4 + 1 : n * 4 : 4]
                )
            )
            self.flags = bytes(map(self.record_flags.__getitem__, self.ids))
            return self.flags

        def invalidate(self):
            self.stream = None
            self.snapshot = None
            self.ids = None
            self.codes = None
            self.flags = None
            self.candidates_cache.clear()

    _MEM = frozenset(
        x
        for x, name in enumerate(OPCODE_NAMES)
        if name in ("ldr", "str", "ldur", "stur")
    )
    _BEGIN = frozenset(
        x
        for x, name in enumerate(OPCODE_NAMES)
        if name.startswith(("ldaxr", "ldxr", "ldaxp", "ldxp"))
    )
    _END = frozenset(
        x
        for x, name in enumerate(OPCODE_NAMES)
        if name == "clrex" or name.startswith(("stlxr", "stxr", "stlxp", "stxp"))
    )

    def sparse_pair(ctx, records, cache, *, enabled=True):
        """Original ordered pair/barrier/exclusive semantics; copy untouched runs."""
        from .self_backend_aarch64_typed_pair import _pair

        assert records is cache.ids and not ctx.verify_each
        flags = cache.event_flags()
        codes = cache.sequence()
        barriers = (m.start() for m in re.finditer(b"[\x01\x05]", flags))
        candidates = cache.positions(
            tuple(_BEGIN | _END | (_MEM if enabled else frozenset()))
        )
        out = []
        depth = 0
        exclusive = False
        cursor = 0
        count = len(records)
        for index in merge(barriers, candidates):
            if index < cursor:
                continue
            rid = records[index]
            if flags[index] & 1:
                barrier = ctx.memory_pair_barrier(rid)
                if barrier is None:
                    raise EncodeError("flat barrier projection disagrees")
                if barrier:
                    depth += 1
                elif depth <= 0:
                    raise BackendUnavailable(
                        "self AArch64 memory-pair pass saw an unmatched barrier end"
                    )
                else:
                    depth -= 1
                if cursor < index:
                    out.extend(records[cursor:index])
                cursor = index + 1
                continue
            opcode = cache.opcode_at(index) if codes[index] == 255 else codes[index]
            if opcode in _BEGIN:
                exclusive = True
            if (
                enabled
                and depth == 0
                and not exclusive
                and index + 1 < count
                and opcode in _MEM
                and (codes[index + 1] in _MEM or codes[index + 1] == 255)
            ):
                if ctx.memory_pair_barrier(records[index + 1]) is None:
                    paired = _pair(ctx, rid, records[index + 1])
                    if paired is not None:
                        if cursor < index:
                            out.extend(records[cursor:index])
                        out.append(paired)
                        cursor = index + 2
                        continue
            if opcode in _END:
                exclusive = False
        if depth != 0:
            raise BackendUnavailable(
                "self AArch64 memory-pair pass saw an unterminated barrier"
            )
        if not cursor:
            return records
        if cursor < count:
            out.extend(records[cursor:])
        return out

    def sparse_nops(ctx, records, cache):
        """Original raw NOP/previous nonempty/following-label semantics."""
        from .self_backend_aarch64_fragments import EMISSION_RECORD_LABEL
        from .self_backend_aarch64_typed_cfg import _is_call

        assert records is cache.ids and not ctx.verify_each
        flags = cache.event_flags()
        raw = ctx.fragments.records
        names = ctx.fragments.symbol_names
        removed = set()
        out = []
        cursor = 0
        count = len(records)
        for match in re.finditer(b"[\x04\x05\x06\x07]", flags):
            index = match.start()
            p = index - 1
            while p >= 0 and (flags[p] & 2 or p in removed):
                p -= 1
            if p < 0:
                continue
            prior = raw.get4_unchecked(records[p])
            if prior.second < 0 or _is_call(ctx.opcode(records[p])):
                continue
            following = index + 1
            while following < count and flags[following] & 2:
                following += 1
            if following < count:
                after = raw.get4_unchecked(records[following])
                if after.second == EMISSION_RECORD_LABEL:
                    name = names[after.first]
                    if name.startswith("L_pcc_smap_") and not name.startswith(
                        "L_pcc_smap_end_"
                    ):
                        out.extend(records[cursor:index])
                        cursor = index + 1
                        removed.add(index)
        out.extend(records[cursor:])
        return out

    def flat_reference(span):
        return type(span) is FlatReference

    def flat_span_length(fragments, span):
        if type(span) is FlatReference:
            span.owner._require(span)
            return span.length
        return fragments.spans.length(span)

    def flat_alias(fragments, span):
        if type(span) is FlatReference:
            return span.owner.alias(span)
        result = fragments.new_fragment()
        fragments.extend_fragment(result, span)
        return result

    def try_flat_stack(fragments, semantics, span, mode, transfer, window_mask):
        # The permit comes only from the private factory. Native and public
        # paths do not possess it and retain the original matcher.
        from .self_backend_aarch64_typed_peepholes import _SpanOwnerTransfer

        if type(span) is FlatReference:
            owner = span.owner
            owner._require(span)
            if mode != 2 or transfer is not None:
                raise EncodeError("flat stack continuation is invalid")
        else:
            if (
                mode != 1
                or type(transfer) is not _SpanOwnerTransfer
                or not transfer.valid
                or not getattr(transfer, "flat_sequence", False)
                or transfer.owner is not fragments.spans
                or not flat_methods_stable()
                or window_mask is None
                or not window_mask.valid
                or semantics is not fragments.semantics
                or semantics.verify_each
                or fragments.records._address != 0
                or semantics.headers._address != 0
                or semantics.tokens._address != 0
            ):
                return None
            owner = FlatSequenceOwner(fragments, semantics, span)
            fragments._flat_sequence_owner = owner
            span = owner.current
        try:
            result, changed = flat_stack(owner, span, owner.cache, mode, window_mask)
            if mode == 1:
                if not changed:
                    close_flat_owner(fragments)
                    return None
                transfer.revoke()
                result = owner.retire(result)
            return result
        except BaseException:
            close_flat_owner(fragments)
            raise

    def init_flat_pass(p, fragments, semantics, span, window_mask):
        if type(span) is not FlatReference:
            return False
        from .self_backend_aarch64_typed_pass_context import _exact_host_headers

        owner = span.owner
        owner._require(span)
        if owner.fragments is not fragments or owner.semantics is not semantics:
            raise EncodeError("flat pass owner mismatch")
        semantics.require_complete(fragments.records, len(fragments.symbol_names))
        p.window_mask = window_mask
        p.fragments = fragments
        p.semantics = semantics
        p.decoded_limit = fragments.records._length // 4
        p.host_header_limit = min(p.decoded_limit, semantics.complete_records)
        p.host_headers = _exact_host_headers(fragments, semantics, p.host_header_limit)
        p.opcodes = fragments.decoded_opcodes
        p.token_lists = fragments.decoded_tokens
        p.ids = borrow_ids(span.ids)
        p.output = CompilerIntArena()
        p._flat_ref = span
        owner.cache.bind(owner, span, span.ids)
        try:
            p.result = fragments.new_fragment()
        except Exception:
            detach_and_close(p.ids)
            p.output.close()
            raise
        return True

    def finish_flat_pass(p):
        span = getattr(p, "_flat_ref", None)
        if span is None:
            return None
        if p.window_mask is not None:
            p.window_mask.finish_edits(p.output, p.semantics.headers)
        ids = p.output._values
        if (
            type(ids) is not list
            or p.output._address != 0
            or len(ids) != p.output._length
        ):
            raise EncodeError("flat output arena invalid")
        result = span.owner.publish(span, ids, True)
        if result.ids is ids:
            p.output._values = []
            p.output._length = 0
        return result

    def detach_flat_pass(p):
        if getattr(p, "_flat_ref", None) is not None:
            p.ids._values = []
            p.ids._length = 0

    def flat_positions(p, opcodes):
        span = getattr(p, "_flat_ref", None)
        if span is None:
            return None
        owner = span.owner
        owner._require(span)
        if p.ids._values is not span.ids:
            raise EncodeError("flat input arena invalid")
        return owner.cache.positions(opcodes)

    def flat_scalar_view(p):
        if getattr(p, "_flat_ref", None) is None:
            return None
        span = p._flat_ref
        span.owner._require(span)
        return (
            p.fragments.records._values,
            p.semantics.headers._values,
            p.semantics.tokens._values,
        )

    def flat_read_span(ctx, span):
        if type(span) is not FlatReference:
            return None
        owner = span.owner
        owner._require(span)
        if ctx.fragments is not owner.fragments or ctx.semantics is not owner.semantics:
            raise EncodeError("flat context owner mismatch")
        ctx._flat_ref = span
        return owner.cache.bind(owner, span, span.ids)

    def flat_write_span(ctx, records):
        span = getattr(ctx, "_flat_ref", None)
        if span is None:
            return None
        return span.owner.publish(span, records, False)

    def flat_cfg_candidates(ctx, records, opcodes):
        span = getattr(ctx, "_flat_ref", None)
        if span is None:
            return None
        owner = span.owner
        owner._require(span)
        if records is not span.ids:
            raise EncodeError("flat CFG sequence mismatch")
        return owner.cache.positions((0,)), owner.cache.positions(tuple(opcodes))

    def try_flat_pair(ctx, records, enabled):
        span = getattr(ctx, "_flat_ref", None)
        if span is None:
            return None
        return sparse_pair(ctx, records, span.owner.cache, enabled=enabled)

    def try_flat_nops(ctx, records):
        span = getattr(ctx, "_flat_ref", None)
        if span is None:
            return None
        return sparse_nops(ctx, records, span.owner.cache)

    def flat_retire(fragments, span, permission, phase_timing, run_kind):
        if type(span) is not FlatReference:
            return None
        from .self_backend_aarch64_typed_peepholes import (
            _observe_peephole_boundary_permission,
        )

        _observe_peephole_boundary_permission(permission, phase_timing)
        if (
            permission is None
            or not permission.valid
            or permission.fragments is not fragments
        ):
            # A canonical owner was already consumed. Fail closed if the private
            # timing authority changed rather than silently exposing a fake span.
            raise EncodeError("flat owner retirement authority is unavailable")
        if run_kind not in (-3, -2) or span.checked != (run_kind == -3):
            raise EncodeError("flat owner retirement marker is invalid")
        permission.revoke()
        return span.owner.retire(span)

    def seal_flat_publication(span):
        if type(span) is FlatReference:
            span.owner.seal_publication(span)

    def flat_publication_ids(fragments, span):
        if type(span) is not FlatReference:
            return None
        if span.owner.fragments is not fragments:
            raise EncodeError("flat publication owner mismatch")
        span.owner.require_publication(span)
        return span.ids

    def flat_publication_words(records):
        if (type(records) is CompilerIntArena and records._address == 0
                and not records._closed and is_packed_host_lane(records._values)
                and records._length == len(records._values)
                and _packed_projection_stable()):
            return records._values
        return None

    def flat_fallthrough_source(fragments, span):
        if type(span) is not FlatReference:
            return None
        span.owner._require(span)
        if span.owner.fragments is not fragments:
            raise EncodeError("flat fallthrough owner mismatch")
        return borrow_ids(span.ids)

    def flat_fallthrough_finish(span, kept):
        result = span.owner.publish(span, kept._values, False)
        if result.ids is kept._values:
            kept._values = []
            kept._length = 0
        return result

    def close_flat_owner(fragments):
        owner = getattr(fragments, "_flat_sequence_owner", None)
        if owner is not None:
            fragments._flat_sequence_owner = None
            owner.close()

    def close_flat_publication(span):
        if type(span) is FlatReference:
            close_flat_owner(span.owner.fragments)
