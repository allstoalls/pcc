"""CI-only exact event-sequence tests for the final typed CFG passes."""
import pytest

from pcc.backend import self_backend_aarch64_typed_cfg as typed
from pcc.backend import self_backend_aarch64_darwin as reference
from pcc.backend.self_backend_aarch64_semantics import TOKEN_IMMEDIATE, TOKEN_REGISTER, TOKEN_SYMBOL


class Events:
    """Fixture provenance supplied before encoding, never decoded from text."""
    # The CFG helpers cache decoded records below this ID; the model has none.
    decoded_limit = 0

    def __init__(self):
        self.names = []
        self.events = []

    def intern(self, name):
        if name not in self.names:
            self.names.append(name)
        return self.names.index(name)

    def symbol(self, symbol):
        return self.names[symbol]

    def add(self, text, opcode="", operands=(), label=None, directive=False, empty=False):
        record = len(self.events)
        self.events.append((text, opcode, list(operands), label, directive, empty))
        return record

    def emit(self, opcode, operands):
        target = self.symbol(operands[-1][1])
        if opcode in ("cbz", "cbnz", "tbz", "tbnz"):
            reg = operands[0][1]
            spelling = ("w" + str(reg - 32)) if reg >= 32 else ("x" + str(reg))
            if opcode in ("tbz", "tbnz"):
                spelling += ", #" + str(operands[1][1])
            text = "  " + opcode + " " + spelling + ", " + target
        else:
            text = "  " + opcode + " " + target
        return self.add(text, opcode, operands)

    def branch(self, opcode, name, reg=9):
        tokens = [(TOKEN_SYMBOL, self.intern(name), 0, 0)]
        if opcode in ("cbz", "cbnz"):
            tokens.insert(0, (TOKEN_REGISTER, reg, 0, 0))
        elif opcode in ("tbz", "tbnz"):
            tokens[:0] = [(TOKEN_REGISTER, reg, 0, 0), (TOKEN_IMMEDIATE, 3, 0, 0)]
        return self.emit(opcode, tokens)

    def mark(self, name):
        return self.add(name + ":", label=self.intern(name))

    def opcode(self, record):
        return self.events[record][1]

    def operands(self, record):
        return list(self.events[record][2])

    def label(self, record):
        return self.events[record][3]

    def is_directive(self, record):
        return self.events[record][4]

    def is_empty(self, record):
        return self.events[record][5]

    def text(self, records):
        return [self.events[record][0] for record in records]


def _sparse_thread(ctx, records, metadata=()):
    events = [i for i, r in enumerate(records) if not ctx.opcode(r)]
    branches = [i for i, r in enumerate(records) if typed._branch(ctx, r) is not None]
    return typed._thread_trampoline_branches_host(ctx, records, metadata, (events, branches))


# tbz/tbnz reach +/-32 KiB like cbz/cbnz, so both owners give them the same
# 6000-event guard (9e9a0e175 added the test branches to both passes).
@pytest.mark.parametrize("padding", [0, 5995, 5996, 5997])
@pytest.mark.parametrize("opcode", ["b", "cbz", "cbnz", "tbz", "tbnz", "b.ne"])
def test_threading_uses_all_event_distances(opcode, padding):
    ctx = Events()
    records = [ctx.mark("_first"), ctx.branch(opcode, "L_trampoline"), ctx.branch("b", "L_finish"),
               ctx.mark("L_trampoline"), ctx.branch("b", "L_target")]
    records += [ctx.add("", empty=True) for _ in range(padding)]
    records += [ctx.mark("L_target"), ctx.add("  ret", "ret"), ctx.mark("L_finish")]
    expected = reference._thread_trampoline_branches(ctx.text(records))
    assert ctx.text(typed.thread_trampoline_branches_records(ctx, records)) == expected
    assert ctx.text(_sparse_thread(ctx, records)) == expected


@pytest.mark.parametrize("protect", [False, True])
@pytest.mark.parametrize("cycle", [False, True])
def test_module_threading_cycles_metadata_and_fallthrough(protect, cycle):
    ctx = Events()
    records = [ctx.mark("_f"), ctx.branch("b", "L_a"), ctx.mark("L_a"), ctx.branch("b", "L_b"),
               ctx.mark("L_b"), ctx.branch("b", "L_a" if cycle else "L_end"),
               ctx.mark("L_pcc_smap_1"), ctx.branch("b", "L_end"), ctx.mark("_g"),
               ctx.branch("b", "L_a"), ctx.mark("L_end"), ctx.add("  ret", "ret")]
    metadata = {"L_a"} if protect else set()
    expected = reference._thread_trampoline_branches(ctx.text(records), metadata)
    actual = typed.thread_trampoline_branches_records(ctx, records, [ctx.intern(name) for name in metadata])
    assert ctx.text(actual) == expected
    assert ctx.text(_sparse_thread(ctx, records, {ctx.intern(name) for name in metadata})) == expected


def test_sparse_thread_repeated_labels_keep_dense_diagnostics():
    ctx = Events()
    records = [ctx.mark("_f"), ctx.branch("b", "L_a"), ctx.mark("L_a"),
               ctx.branch("b", "L_end"), ctx.mark("L_a"), ctx.add("  ret", "ret"),
               ctx.mark("L_end"), ctx.add("  ret", "ret")]
    dense = typed.thread_trampoline_branches_records(ctx, records)
    assert ctx.text(_sparse_thread(ctx, records)) == ctx.text(dense)


def test_sparse_thread_visits_branch_references_once(monkeypatch):
    original = typed._branch
    for size in (16, 64, 256):
        ctx = Events()
        records = [ctx.mark("_f")] + [ctx.branch("b.ne", "L_end") for _ in range(size)]
        records += [ctx.branch("b", "L_a"), ctx.mark("L_a"), ctx.branch("b", "L_end"),
                    ctx.mark("L_end"), ctx.add("  ret", "ret")]
        expected = ctx.text(typed.thread_trampoline_branches_records(ctx, records))
        visits = []
        def counted(owner, record):
            visits.append(record)
            return original(owner, record)
        with monkeypatch.context() as patch:
            patch.setattr(typed, "_branch", counted)
            result = typed._thread_trampoline_branches_host(
                ctx, records, (), ([0, size + 2, size + 4], [*range(1, size + 2), size + 3]))
        assert ctx.text(result) == expected
        assert visits.count(records[1]) == 1
        assert len(visits) <= size + 5


@pytest.mark.parametrize("padding", [0, 1, 16, 256])
def test_retained_trampoline_empty_run_keeps_linear_probe_count(monkeypatch, padding):
    ctx = Events()
    blank = ctx.add("", empty=True)
    records = [ctx.mark("_f"), ctx.branch("b", "L_trampoline"),
               ctx.branch("b", "L_end"), ctx.mark("L_trampoline"),
               ctx.branch("b", "L_target")]
    records += [blank] * padding
    records += [ctx.mark("L_target"), ctx.add("  ret", "ret"), ctx.mark("L_end")]
    original = list(records)
    metadata = {"L_trampoline"}
    expected = reference._thread_trampoline_branches(ctx.text(records), metadata)
    probes = 0
    is_empty = ctx.is_empty

    def counted_empty(record):
        nonlocal probes
        probes += 1
        return is_empty(record)

    monkeypatch.setattr(ctx, "is_empty", counted_empty)
    actual = typed.thread_trampoline_branches_records(ctx, records, [ctx.intern("L_trampoline")])
    assert records == original
    assert ctx.text(actual) == expected
    assert "L_trampoline:" in expected and expected.count("") == padding
    # Structural work bound, not a timing claim. Retained blanks must not each
    # rescan the entire preceding blank run during trampoline cleanup.
    assert probes <= 2 * len(records)


@pytest.mark.parametrize("opcode", ["cbz", "cbnz", "b.eq", "b.cs", "b.hs", "b.al"])
@pytest.mark.parametrize("proof", [False, True])
def test_cold_fallthrough_requires_exact_proof_and_condition_alias(opcode, proof):
    ctx = Events()
    records = [ctx.mark("_f"), ctx.mark("L_source"), ctx.mark("L_pcc_smap_1"),
               ctx.branch(opcode, "L_success"), ctx.branch("b", "L_error"),
               ctx.add("", empty=True), ctx.mark("L_success"), ctx.add("  ret", "ret"),
               ctx.mark("L_error"), ctx.add("  ret", "ret")]
    edges = [("L_source", "L_error", "L_success")] if proof else []
    expected = reference._fold_cond_branch_to_fallthrough(ctx.text(records), edges)
    ids = [tuple(ctx.intern(name) for name in edge) for edge in edges]
    assert ctx.text(typed.fold_cond_branch_to_fallthrough_records(ctx, records, ids)) == expected


@pytest.mark.parametrize("size", [8, 32, 128])
def test_owned_cold_fallthrough_index_has_linear_label_lookup_count(size):
    ctx = Events()
    records = [ctx.mark("_f")]
    edges = []
    for i in range(size):
        source, success, error = ("L_source_" + str(i), "L_success_" + str(i),
                                  "L_error_" + str(i))
        records.extend([
            ctx.mark(source), ctx.mark("L_pcc_smap_" + str(i)),
            ctx.branch("b.eq", success), ctx.branch("b", error),
            ctx.mark(success), ctx.add("  ret", "ret"),
            ctx.mark(error), ctx.add("  ret", "ret"),
        ])
        edges.append((ctx.intern(source), ctx.intern(error), ctx.intern(success)))
    expected = ctx.text(typed.fold_cond_branch_to_fallthrough_records(ctx, records, edges))

    class IndexedProofs(dict):
        def __init__(self):
            super().__init__((source, (error, success)) for source, error, success in edges)
            self.probes = 0

        def get(self, source, default=None):
            self.probes += 1
            return super().get(source, default)

    class NoIteration:
        def __iter__(self):
            raise AssertionError("owned proof index must not scan the edge list")

    index = IndexedProofs()
    actual = typed.fold_cond_branch_to_fallthrough_records(
        ctx, records, NoIteration(), source_edge_index=index,
    )
    assert ctx.text(actual) == expected
    assert index.probes == 3 * size  # three ordinary labels per site, not the stack map


@pytest.mark.parametrize("middle", ["empty", "directive", "nop", "label"])
def test_fallthrough_deletion_crosses_only_empty_events(middle):
    ctx = Events()
    event = {"empty": ctx.add("", empty=True), "directive": ctx.add(".p2align 2", directive=True),
             "nop": ctx.add("  nop", "nop"), "label": ctx.mark("L_alias")}[middle]
    records = [ctx.branch("b", "L_target"), event, ctx.mark("L_target")]
    expected = reference._drop_fallthrough_uncond_branches(ctx.text(records))
    assert ctx.text(typed.drop_fallthrough_uncond_branches_records(ctx, records)) == expected


def test_empty_labels_keep_stackmap_metadata_nop_and_module_eof():
    ctx = Events()
    records = [ctx.mark("L_dead"), ctx.add("", empty=True), ctx.mark("L_metadata"),
               ctx.mark("L_pcc_smap_1"), ctx.mark("L_nop"), ctx.add("  nop", "nop"),
               ctx.mark("L_end"), ctx.mark("_next"), ctx.mark("L_eof")]
    expected = reference._drop_unreferenced_empty_local_labels(ctx.text(records), {"L_metadata"})
    actual = typed.drop_unreferenced_empty_local_labels_records(ctx, records, [ctx.intern("L_metadata")])
    assert ctx.text(actual) == expected


@pytest.mark.parametrize("padding", [199995, 199996, 199997])
def test_conditional_threading_exact_two_hundred_thousand_event_guard(padding):
    ctx = Events()
    blank = ctx.add("", empty=True)
    records = [ctx.mark("_f"), ctx.branch("b.eq", "L_trampoline"), ctx.branch("b", "L_end"),
               ctx.mark("L_trampoline"), ctx.branch("b", "L_target")]
    records += [blank] * padding
    records += [ctx.mark("L_target"), ctx.add("  ret", "ret"), ctx.mark("L_end")]
    expected = reference._thread_trampoline_branches(ctx.text(records))
    assert ctx.text(typed.thread_trampoline_branches_records(ctx, records)) == expected


def test_trampoline_nontrivial_body_stops_after_second_instruction():
    class CountingEvents(Events):
        def __init__(self):
            super().__init__()
            self.empty_reads = 0

        def is_empty(self, record):
            self.empty_reads += 1
            return super().is_empty(record)

    ctx = CountingEvents()
    records = [ctx.mark("L_body"), ctx.add("", empty=True)]
    records += [ctx.add("  nop", "nop") for _ in range(1000)]
    assert typed.thread_trampoline_branches_records(ctx, records) == records
    assert ctx.empty_reads == 3


def test_shared_local_label_decode_uses_only_family_lane_for_instruction(monkeypatch):
    monkeypatch.delenv("PCC_DEBUG_AARCH64_VERIFY_EACH", raising=False)
    from pcc.backend.self_backend_aarch64_fragments import AArch64EmissionFragments
    from pcc.backend.self_backend_aarch64_typed_pass_context import TypedPassContext

    fragments = AArch64EmissionFragments(capture_semantics=True)
    try:
        ctx = TypedPassContext(fragments, fragments.semantics)
        instruction = ctx.emit("nop", [])
        span = fragments.new_fragment()
        fragments.append_label(span, "L_target")
        label_id = fragments.symbol_ids["L_target"]
        ctx = TypedPassContext(fragments, fragments.semantics)
        reads = []
        original = ctx.label

        def count(record):
            reads.append(record)
            return original(record)

        monkeypatch.setattr(ctx, "label", count)
        assert typed._local(ctx, instruction) is None
        label_record = ctx.read_span(span)[0]
        assert typed._local(ctx, label_record) == label_id
        assert reads == [label_record]
    finally:
        fragments.close()


def test_host_sparse_trampoline_candidates_match_dense_exact_event_ids(monkeypatch):
    from pcc.backend.self_backend_aarch64_fragments import AArch64EmissionFragments, EMISSION_RECORD_EMPTY
    from pcc.backend.self_backend_value_arena import CompilerInt4
    from pcc.backend.self_backend_aarch64_typed_pass_context import TypedPassContext

    monkeypatch.delenv("PCC_DEBUG_AARCH64_VERIFY_EACH", raising=False)
    owner = AArch64EmissionFragments(capture_semantics=True)
    try:
        span = owner.new_fragment()
        owner.append_label(span, "_entry")
        owner.append_branch(span, "b", "L_tramp")
        for _ in range(80):
            owner.append_nop(span)
        owner.append_branch(span, "b", "L_done")
        owner.append_label(span, "L_tramp")
        owner._append_record(span, CompilerInt4(0, EMISSION_RECORD_EMPTY, 0, -1))
        owner.append_branch(span, "b", "L_target")
        owner._append_record(span, CompilerInt4(0, EMISSION_RECORD_EMPTY, 0, -1))
        owner.append_label(span, "L_target")
        owner.append_branch(span, "b", "L_done")
        owner.append_label(span, "L_pcc_smap_1")
        owner.append_nop(span)
        owner.append_label(span, "L_done")
        owner.append_nop(span)
        ctx = TypedPassContext(owner, owner.semantics)
        records = ctx.read_span(span)
        candidates = typed._host_cfg_candidates(ctx, records)
        assert candidates is not None
        events, branches = candidates
        assert len(events) < len(records) // 4
        assert len(branches) == 4
        dense = typed.thread_trampoline_branches_records(ctx, records)
        sparse = typed._thread_trampoline_branches_host(ctx, records, (), candidates)
        # Rewritten record IDs differ; compare every record's four raw
        # fields and exact semantic opcode/operands in original order.
        def projection(ids):
            return [(ctx.record(r), ctx.opcode(r), ctx.operands(r)) for r in ids]
        assert projection(sparse) == projection(dense)
    finally:
        owner.close()


def test_host_sparse_cold_fold_and_label_cleanup_match_dense(monkeypatch):
    from pcc.backend.self_backend_aarch64_fragments import AArch64EmissionFragments, EMISSION_RECORD_EMPTY
    from pcc.backend.self_backend_value_arena import CompilerInt4
    from pcc.backend.self_backend_aarch64_typed_pass_context import TypedPassContext

    monkeypatch.delenv("PCC_DEBUG_AARCH64_VERIFY_EACH", raising=False)
    owner = AArch64EmissionFragments(capture_semantics=True)
    try:
        span = owner.new_fragment()
        owner.append_label(span, "_entry")
        owner.append_label(span, "L_source")
        for _ in range(40):
            owner.append_nop(span)
        owner.append_branch(span, "cbz", "L_success", "x9")
        owner.append_branch(span, "b", "L_error")
        owner._append_record(span, CompilerInt4(0, EMISSION_RECORD_EMPTY, 0, -1))
        owner.append_label(span, "L_success")
        owner.append_label(span, "L_empty")
        owner._append_record(span, CompilerInt4(0, EMISSION_RECORD_EMPTY, 0, -1))
        owner.append_label(span, "L_pcc_smap_1")
        owner.append_nop(span)
        owner.append_label(span, "L_error")
        owner.append_nop(span)
        ctx = TypedPassContext(owner, owner.semantics)
        records = ctx.read_span(span)
        candidates = typed._host_cfg_candidates(ctx, records)
        assert candidates is not None
        edge = {owner.symbol_ids["L_source"]: (owner.symbol_ids["L_error"], owner.symbol_ids["L_success"])}
        dense = typed.fold_cond_branch_to_fallthrough_records(ctx, records, (), source_edge_index=edge)
        sparse = typed._fold_cond_branch_to_fallthrough_host(ctx, records, edge, candidates)
        def projection(ids):
            return [(ctx.record(r), ctx.opcode(r), ctx.operands(r)) for r in ids]
        assert projection(sparse) == projection(dense)
        assert len(sparse) == len(records) - 1
        dense_labels = typed.drop_unreferenced_empty_local_labels_records(ctx, sparse)
        sparse_labels = typed._drop_unreferenced_empty_local_labels_host(
            ctx, sparse, (), typed._host_cfg_candidates(ctx, sparse),
        )
        assert projection(sparse_labels) == projection(dense_labels)
        assert len(sparse_labels) < len(sparse)
    finally:
        owner.close()


def test_sparse_metadata_gate_excludes_external_callbacks():
    class Metadata:
        def __iter__(self):
            raise AssertionError("must not traverse an external proof to select the host path")

    class Label(int):
        pass

    assert typed._host_static_metadata(())
    assert typed._host_static_metadata({0, 7})
    assert not typed._host_static_metadata(Metadata())
    assert not typed._host_static_metadata((Label(7),))


class _NativeHeaders:
    """Native header storage model: every read is one aligned opcode word."""

    def __init__(self, words, address=4096):
        self.words = list(words)
        self.address = address
        self.loads = []
        self.arena = type("Arena", (), {})()
        self.arena._address = address
        self.arena._length = len(self.words)
        self.arena._closed = False

    def load(self, base, offset):
        assert base == self.address and offset % 32 == 0 and 0 <= offset // 8 < len(self.words)
        self.loads.append(offset)
        return self.words[offset // 8]

    def bind(self, monkeypatch):
        monkeypatch.setattr(typed, "int_to_ptr", lambda address: address)
        monkeypatch.setattr(typed, "load_i64", self.load)


def _cfg_opcode(name):
    from pcc.backend.self_backend_aarch64_semantics import semantic_opcode_id
    return 0 if name == "event" else semantic_opcode_id(name)


@pytest.mark.parametrize("names,order", [
    (("event", "b", "nop", "b.eq", "cbz", "event", "add", "tbnz", "cbnz", "tbz", "b.ne", "bl"),
     (11, 0, 3, 3, 1, 5, 2, 4, 6, 7, 8, 9, 10)),
    (("nop", "add", "bl", "ret"), (3, 2, 1, 0)),
    (("event", "event"), (1, 0, 1)),
    ((), ()),
])
def test_native_cfg_candidates_match_list_scan(monkeypatch, names, order):
    # The compiled compiler keeps headers in malloc storage. Its candidate
    # scan reads one opcode word per live ID, in live order, and finds the
    # same zero-header events and branches as the host list scan.
    words = [x for name in names for x in (_cfg_opcode(name), 1, 0, 0)]
    model = _NativeHeaders(words)
    model.bind(monkeypatch)
    records = list(order)
    events, branches = typed._native_cfg_candidates(model.arena, records)
    expected_events = [i for i, r in enumerate(records) if words[r * 4] == 0]
    expected_branches = [i for i, r in enumerate(records)
                         if words[r * 4] in typed._CFG_BRANCH_OPCODE_IDS]
    assert (events, branches) == (expected_events, expected_branches)
    assert model.loads == [r * 32 for r in records]


@pytest.mark.parametrize("kind", ("past_end", "negative", "closed", "bad_opcode", "negative_opcode"))
def test_native_cfg_candidates_deny_to_dense_route(monkeypatch, kind):
    words = [x for name in ("event", "b", "nop") for x in (_cfg_opcode(name), 1, 0, 0)]
    records = [0, 1, 2]
    if kind == "past_end":
        records.append(3)
    elif kind == "negative":
        records.append(-1)
    elif kind == "bad_opcode":
        words[8] = len(typed._CFG_BRANCH_OPCODE_TABLE)
    elif kind == "negative_opcode":
        words[8] = -5
    model = _NativeHeaders(words)
    if kind == "closed":
        model.arena._closed = True
    model.bind(monkeypatch)
    assert typed._native_cfg_candidates(model.arena, records) is None
    # A denied scan never reads outside the arena.
    assert all(offset // 8 < len(words) for offset in model.loads)


def test_compiled_compiler_cfg_passes_take_sparse_route(monkeypatch):
    # pcc1's arenas are native (address != 0) and it has no CPython flat
    # owner. Its three CFG passes must still get candidates instead of
    # visiting every record, and the candidates match the dense order.
    from types import SimpleNamespace
    from pcc.backend.self_backend_aarch64_fragments import AArch64EmissionFragments, EMISSION_RECORD_EMPTY
    from pcc.backend.self_backend_value_arena import CompilerInt4
    from pcc.backend.self_backend_aarch64_typed_pass_context import TypedPassContext

    monkeypatch.delenv("PCC_DEBUG_AARCH64_VERIFY_EACH", raising=False)
    owner = AArch64EmissionFragments(capture_semantics=True)
    try:
        span = owner.new_fragment()
        owner.append_label(span, "_entry")
        owner.append_branch(span, "b", "L_tramp")
        for _ in range(20):
            owner.append_nop(span)
        owner.append_branch(span, "cbz", "L_done", "x9")
        owner.append_label(span, "L_tramp")
        owner._append_record(span, CompilerInt4(0, EMISSION_RECORD_EMPTY, 0, -1))
        owner.append_branch(span, "b", "L_target")
        owner.append_label(span, "L_target")
        owner.append_branch(span, "b.eq", "L_done")
        owner.append_label(span, "L_done")
        owner.append_nop(span)
        ctx = TypedPassContext(owner, owner.semantics)
        records = ctx.read_span(span)
        headers = owner.semantics.headers
        words = list(headers._values)
        model = _NativeHeaders(words, address=8192)
        model.bind(monkeypatch)
        monkeypatch.setattr(typed, "sys", SimpleNamespace(implementation=SimpleNamespace(name="pcc")))
        headers._address = model.address
        try:
            candidates = typed._host_cfg_candidates(ctx, records)
        finally:
            headers._address = 0
        assert candidates is not None
        events, branches = candidates
        assert events == [i for i, r in enumerate(records) if words[r * 4] == 0]
        assert branches == [i for i, r in enumerate(records)
                            if words[r * 4] in typed._CFG_BRANCH_OPCODE_IDS]
        assert len(branches) == 4
        assert model.loads == [r * 32 for r in records]
        dense = typed.thread_trampoline_branches_records(ctx, records)
        sparse = typed._thread_trampoline_branches_host(ctx, records, (), candidates)

        def projection(ids):
            return [(ctx.record(r), ctx.opcode(r), ctx.operands(r)) for r in ids]
        assert projection(sparse) == projection(dense)
    finally:
        owner.close()


def _loop_nop_owner():
    from pcc.backend.self_backend_aarch64_fragments import AArch64EmissionFragments, EMISSION_RECORD_EMPTY
    from pcc.backend.self_backend_value_arena import CompilerInt4

    owner = AArch64EmissionFragments(capture_semantics=True)
    span = owner.new_fragment()
    empty = CompilerInt4(0, EMISSION_RECORD_EMPTY, 0, -1)
    owner.append_label(span, "_entry")
    owner.append_nop(span)                      # no previous instruction
    owner.append_move(span, "x9", "x10")
    owner.append_nop(span)                      # dropped: smap label follows
    owner._append_record(span, empty)
    owner.append_label(span, "L_pcc_smap_1")
    owner.append_call(span, "_callee")
    owner.append_nop(span)                      # kept: previous is a call
    owner.append_label(span, "L_pcc_smap_2")
    owner.append_memory(span, "ldr", "x9", "x29", 16)
    owner.append_nop(span)                      # kept: end label follows
    owner.append_label(span, "L_pcc_smap_end_2")
    owner.append_move(span, "x11", "x12")
    owner.append_nop(span)                      # kept: plain local label
    owner.append_label(span, "L_other")
    owner.append_move(span, "x13", "x14")
    owner.append_nop(span)                      # kept: a nop follows
    owner.append_nop(span)                      # dropped: previous nop, smap follows
    owner.append_label(span, "L_pcc_smap_3")
    owner.append_move(span, "x15", "x16")
    owner.append_nop(span)                      # kept: nothing follows
    owner._append_record(span, empty)
    return owner, span


def test_native_loop_nop_scan_matches_record_pass(monkeypatch):
    # pcc1 reads the family and word lanes of native records directly
    # instead of building a four-lane record value per event.
    from pcc.backend.self_backend_aarch64_typed_pass_context import TypedPassContext

    monkeypatch.delenv("PCC_DEBUG_AARCH64_VERIFY_EACH", raising=False)
    owner, span = _loop_nop_owner()
    try:
        ctx = TypedPassContext(owner, owner.semantics)
        records = ctx.read_span(span)
        expected = typed.drop_loop_separator_nops_records(ctx, records)
        words = list(owner.records._values)

        def load(base, offset):
            assert base == 512 and offset % 8 == 0 and offset % 32 in (0, 8)
            return words[offset // 8]
        monkeypatch.setattr(typed, "load_i64", load)
        assert typed._drop_loop_separator_nops_native(ctx, records, 512) == expected
        assert len(expected) == len(records) - 2
    finally:
        owner.close()


def test_native_prepass_opcode_settles_instructions_without_caches(monkeypatch):
    # With native headers, instruction records answer branch/label/boundary
    # questions from the opcode lane and add no per-record cache entries.
    from pcc.backend.self_backend_aarch64_typed_pass_context import TypedPassContext

    monkeypatch.delenv("PCC_DEBUG_AARCH64_VERIFY_EACH", raising=False)
    owner, span = _loop_nop_owner()
    try:
        owner.append_branch(span, "b", "L_other")
        owner.append_branch(span, "cbz", "L_other", "x9")
        ctx = TypedPassContext(owner, owner.semantics)
        records = ctx.read_span(span)
        expected = [(typed._decode_branch(ctx, r), typed._decode_local(ctx, r),
                     typed._decode_boundary(ctx, r)) for r in records]
        from pcc.backend import self_backend_aarch64_typed_pass_context as context
        words = list(owner.semantics.headers._values)
        for module in (typed, context):
            monkeypatch.setattr(module, "int_to_ptr", lambda address: address)
            monkeypatch.setattr(module, "load_i64", lambda base, offset: words[offset // 8])
        ctx.host_headers = None
        ctx.native_headers = True
        for cache in (ctx.branches, ctx.local_labels, ctx.boundaries):
            cache.clear()
        actual = [(typed._branch(ctx, r), typed._local(ctx, r), typed._boundary(ctx, r)) for r in records]
        assert actual == expected
        events = {r for r in records if words[r * 4] == 0}
        branches = {r for r in records if words[r * 4] in typed._CFG_BRANCH_OPCODE_IDS}
        assert set(ctx.local_labels) == events and set(ctx.boundaries) == events
        assert set(ctx.branches) == branches and len(branches) == 2
    finally:
        owner.close()


@pytest.mark.parametrize("size", [64, 256, 1024])
@pytest.mark.parametrize("as_text", [False, True])
def test_trampoline_resolution_visits_each_edge_once(size, as_text):
    class Edges(dict):
        reads = 0

        def __getitem__(self, key):
            self.reads += 1
            return super().__getitem__(key)

    def label(i):
        return f"L{i}" if as_text else i

    for cycle in (False, True):
        edges = Edges((label(i), label(i + 1)) for i in range(size))
        if cycle:
            edges[label(size)] = label(size // 2)
            edges[label(-1)] = label(size - 1)
        resolved = typed.resolve_trampolines(edges)
        assert edges.reads <= len(edges)
        for i in range(size):
            assert resolved[label(i)] == label(max(i, size // 2) if cycle else size)
        if cycle:
            assert resolved[label(size)] == label(size)
            assert resolved[label(-1)] == label(size - 1)


@pytest.mark.parametrize("name", ["", "L_1", "0", "4_a", "α.0", "x.y/z", "a$\n#", ".dot"])
def test_block_label_keeps_ascii_grammar(name):
    import re
    from pcc.backend.self_backend_aarch64_darwin_symbols import sanitize_label

    assert sanitize_label(name) == re.sub(r"[^A-Za-z0-9_]", "_", name.replace(".", "dot"))
