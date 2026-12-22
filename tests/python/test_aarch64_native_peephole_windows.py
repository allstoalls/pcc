"""Native sparse windows are necessary-only producer proofs, not new rewrites."""
from itertools import product
from types import SimpleNamespace

import pytest

from pcc.backend import self_backend_aarch64_semantics as sem
from pcc.backend import self_backend_aarch64_typed_peepholes as typed
from pcc.backend.self_backend_aarch64_window_mask import NecessaryWindowMask
from pcc.backend.self_backend_value_arena import CompilerIntArena
from tests.python import test_aarch64_typed_peepholes as oracle
from tests.python.test_aarch64_owned_cset import window as cset_window


class _RawModel:
    """Every read must be scalar, aligned, and within its exact arena."""
    def __init__(self, ids, header_words):
        self.buffers = {100: list(ids), 200: list(header_words)}
        self.loads = []
        self.ids = self._arena(100)
        self.headers = self._arena(200)

    def _arena(self, address):
        words = self.buffers[address]
        return SimpleNamespace(_address=address, _length=len(words),
                               _capacity=len(words), _closed=False)

    def load(self, address, offset):
        assert address in self.buffers and offset % 8 == 0 and offset >= 0
        assert offset // 8 < len(self.buffers[address]), (address, offset)
        self.loads.append((address, offset))
        return self.buffers[address][offset // 8]

    def bind(self, monkeypatch):
        monkeypatch.setattr(typed, "int_to_ptr", lambda address: address)
        monkeypatch.setattr(typed, "load_i64", self.load)


def _op(name):
    return 0 if name == "event" else sem.semantic_opcode_id(name)


def _headers(names):
    return [x for name in names for x in (_op(name), 0, 0, 0)]


def _possible(mode, seq, i):
    a = seq[i:]
    if mode == 1:
        return a[:2] in [("stur", "ldur"), ("sturb", "ldurb")]
    if mode == 2:
        return (len(a) >= 3 and a[1] in ("ldur", "ldurb") and
                (a[0], a[2]) in (("stur", "ldur"), ("sturb", "ldurb")))
    if mode == 3:
        return len(a) >= 2 and a[0] == "movz" and a[1] in ("stur", "str", "sturb", "strb")
    if mode == 4:
        return len(a) >= 2 and a[0] == "mov" and a[1] in ("stur", "str", "sturb", "strb")
    if mode == 5:
        return a[:2] == ("movz", "cmp")
    if mode == 6:
        return a[:2] == ("mov", "cmp")
    if mode == 7:
        return a[:2] in (("mov", "cbz"), ("mov", "cbnz"))
    if mode == 8:
        return a[:2] in (("mov", "add"), ("mov", "sub"))
    if mode == 9:
        return bool(a) and a[0] == "mov"
    if mode == 10:
        return a[:2] == ("mov", "mov")
    if mode == 11:
        return a[:2] in (("movz", "cbz"), ("movz", "cbnz"))
    return len(a) >= 4 and a[:3] == ("cset", "sturb", "and") and a[3] in ("cbz", "cbnz")


@pytest.mark.parametrize("mode,alphabet,width", [
    (1, ("event", "stur", "sturb", "ldur", "ldurb", "mov"), 3),
    (2, ("event", "stur", "sturb", "ldur", "ldurb"), 4),
    (3, ("event", "movz", "mov", "stur", "str", "sturb", "strb"), 3),
    (4, ("event", "movz", "mov", "stur", "str", "sturb", "strb"), 3),
    (5, ("event", "movz", "mov", "cmp", "fcmp"), 3),
    (6, ("event", "movz", "mov", "cmp", "fcmp"), 3),
    (7, ("event", "movz", "mov", "cbz", "cbnz", "b"), 3),
    (8, ("event", "movz", "mov", "add", "sub"), 3),
    (10, ("event", "movz", "mov", "cmp"), 3),
    (11, ("event", "movz", "mov", "cbz", "cbnz", "b"), 3),
    (12, ("event", "cset", "sturb", "and", "cbz", "cbnz"), 4),
])
def test_native_necessary_predicate_exhaustive_live_order(monkeypatch, mode, alphabet, width):
    for seq in product(alphabet, repeat=width):
        # Live order is deliberately not creation order; repeated/opcode-zero
        # records are ordinary retained events, never synthesized windows.
        names = tuple(reversed(seq))
        ids = list(reversed(range(width)))
        model = _RawModel(ids, _headers(names))
        model.bind(monkeypatch)
        for start in range(width + 1):
            expected = next((i for i in range(start, width) if _possible(mode, seq, i)), width)
            actual = (typed._native_next_scratch_move(model.ids, model.headers, start)
                      if mode == 9 else typed._native_next_peephole_candidate(model.ids, model.headers, start, mode))
            assert actual == expected, (mode, seq, start)


@pytest.mark.parametrize("mode,tail", [
    (1, ("sturb", "ldurb")),
    (2, ("sturb", "ldur", "ldurb")),
    (3, ("movz", "str")),
    (4, ("mov", "strb")),
    (5, ("movz", "cmp")),
    (6, ("mov", "cmp")),
    (7, ("mov", "cbnz")),
    (8, ("mov", "sub")),
    (10, ("mov", "mov")),
    (11, ("movz", "cbz")),
    (12, ("cset", "sturb", "and", "cbnz")),
])
def test_native_fixed_mode_finds_last_window_after_sparse_prefix(monkeypatch, mode, tail):
    # The skipped invalid ID must never be read. Every noncandidate event
    # requires just its ID and leading opcode, even on a long scan.
    prefix = 2048
    ids = [-1] + [0] * prefix + list(range(1, len(tail) + 1))
    model = _RawModel(ids, _headers(("event",) + tail))
    model.bind(monkeypatch)
    scan = typed._native_next_peephole_candidate
    assert scan(model.ids, model.headers, 1, mode) == prefix + 1
    assert len(model.loads) == 2 * (prefix + len(tail))
    assert scan(model.ids, model.headers, prefix + 2, mode) == len(ids)


@pytest.mark.parametrize("mode,ids,names", [
    (1, [-1, 0], ("ldur",)),
    (1, [0, 2], ("stur", "ldur")),
    (2, [0, 1, -1], ("stur", "ldur")),
    (3, [0, 2], ("movz", "str")),
    (4, [0, 2], ("mov", "str")),
    (5, [0, 2], ("movz", "cmp")),
    (6, [0, 2], ("mov", "cmp")),
    (7, [0, 2], ("mov", "cbz")),
    (8, [0, 2], ("mov", "add")),
    (9, [-1], ("mov",)),
    (9, [1], ("mov",)),
    (10, [0, 2], ("mov", "mov")),
    (11, [0, 2], ("movz", "cbnz")),
    (12, [0, 1, 2, 4], ("cset", "sturb", "and", "cbnz")),
])
def test_native_scan_denies_invalid_record_before_header_load(monkeypatch, mode, ids, names):
    model = _RawModel(ids, _headers(names))
    model.bind(monkeypatch)
    if mode == 9:
        assert typed._native_next_scratch_move(model.ids, model.headers, 0) == -1
    else:
        assert typed._native_next_peephole_candidate(model.ids, model.headers, 0, mode) == -1


@pytest.mark.parametrize("field,value", [("_closed", True), ("_address", 0), ("_capacity", 0), ("_length", -1)])
def test_native_scan_denies_bad_owner_metadata_without_load(monkeypatch, field, value):
    model = _RawModel([0, 1], _headers(("stur", "ldur")))
    model.bind(monkeypatch)
    setattr(model.ids, field, value)
    assert typed._native_next_peephole_candidate(model.ids, model.headers, 0, 1) == -1
    assert not model.loads


def _stack_items(mode):
    I, R, A, N = oracle.I, oracle.R, oracle.A, oracle.N
    if mode == 1:
        return [I("stur", R("x9"), A(-8)), I("ldur", R("x10"), A(-8))]
    if mode == 2:
        return [I("stur", R("x9"), A(-8)), I("ldur", R("x11"), A(-16)),
                I("ldur", R("x10"), A(-8))]
    if mode == 3:
        return [I("movz", R("x9"), N(0)), I("stur", R("x9"), A(-8)),
                I("mov", R("x9"), R("x10"))]
    if mode == 4:
        return [I("mov", R("w9"), R("w19")), I("sturb", R("w9"), A()),
                I("mov", R("w9"), R("w10"))]
    if mode == 5:
        return [I("movz", R("w10"), N(0)), I("cmp", R("w9"), R("w10")),
                I("mov", R("w10"), R("w11"))]
    if mode == 6:
        return [I("mov", R("w9"), R("w19")), I("cmp", R("w9"), R("w9")),
                I("mov", R("w9"), R("w10"))]
    if mode == 7:
        return [I("mov", R("w9"), R("w19")), I("cbz", R("w9"), oracle.S()), "", I("ret")]
    if mode == 8:
        return [I("mov", R("x9"), R("x19")), I("add", R("x9"), R("x9"), N(1))]
    if mode == 10:
        return [I("mov", R("x9"), R("x19")), I("mov", R("x20"), R("x9")), I("ret")]
    if mode == 11:
        return [I("movz", R("w9"), N(0)), I("cbz", R("w9"), oracle.S()),
                I("movz", R("x10"), N(0)), I("cbnz", R("x10"), oracle.S()),
                I("movz", R("w9"), N(1)), I("cbz", R("w9"), oracle.S()),
                I("movz", R("x9"), N(0)), I("cbnz", R("x10"), oracle.S())]
    return cset_window()


@pytest.mark.parametrize("mode", (1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12))
@pytest.mark.parametrize("gap", (False, True))
def test_native_sparse_selection_preserves_actual_machine_records(monkeypatch, mode, gap):
    items = _stack_items(mode)
    if gap:
        items.insert(1, "")
    items = [oracle.I("nop"), "", "L_begin:"] + items + [oracle.I("nop"), "L_end:"] + items
    expected = []
    exact_scan = typed._native_next_peephole_candidate
    observed = []
    for sparse in (False, True):
        f, s, span, _ = oracle._fixture(items, owned=True)
        try:
            s.require_complete(f.records, len(f.symbol_names))
            mask = NecessaryWindowMask()
            mask.finish_initial()
            # Host-model activation is explicit in this test only. The
            # production gate cannot admit host addresses or custom sinks.
            monkeypatch.setattr(typed, "_native_sparse_window_ready", lambda p, mode, retained: sparse)
            def scan(ids, headers, start, which):
                model = _RawModel(ids._values, headers._values)
                model.bind(monkeypatch)
                n = exact_scan(model.ids, model.headers, start, which)
                observed.append((start, n))
                return n
            monkeypatch.setattr(typed, "_native_next_peephole_candidate", scan)
            old = oracle._ids(f, span)
            owner = f.spans
            cursor = CompilerIntArena()
            try:
                owner.start_cursor(span, cursor)
                first = owner.next_record(cursor)
                result = typed._run(f, s, span, mode, window_mask=mask)
                s.require_complete(f.records, len(f.symbol_names))
                remaining = []
                next_id = owner.next_record(cursor)
                while next_id >= 0:
                    remaining.append(next_id)
                    next_id = owner.next_record(cursor)
                # Old span and cursor retain their exact original generation.
                assert f.spans is owner and [first] + remaining == old
            finally:
                cursor.close()
            assert oracle._ids(f, span) == old
            if mode in (4, 5, 6, 8, 10):
                # Both non-gap known windows must rewrite; inserting one
                # empty event disables the original adjacency predicate.
                assert len(oracle._ids(f, result)) == len(old) - (0 if gap else 2)
            if mode == 7:
                # The taken branch still observes its original preceding mov,
                # so successful edits keep length but change branch records.
                actual_ids = oracle._ids(f, result)
                assert len(actual_ids) == len(old)
                assert (actual_ids == old) == gap
            if mode == 11:
                # Only the matching CBNZ disappears in each copy. A taken
                # CBZ keeps the zero definition and becomes a plain branch.
                assert len(oracle._ids(f, result)) == len(old) - 2
            expected.append((oracle._ids(f, result), list(f.records._values),
                             list(s.headers._values), list(s.tokens._values), list(f.symbol_names)))
        finally:
            f.close()
    assert observed and any(n > start for start, n in observed)
    assert expected[0] == expected[1]


def test_native_sparse_gate_requires_exact_private_validated_state():
    items = _stack_items(1)
    f, s, span, _ = oracle._fixture(items, owned=True)
    try:
        s.require_complete(f.records, len(f.symbol_names))
        mask = NecessaryWindowMask()
        p = typed._Pass(f, s, span, mask)
        try:
            assert not typed._native_sparse_window_ready(p, 1, 0)  # host storage
            # Model only the storage admission check, never dereference these
            # sentinel addresses or close the arenas while they are installed.
            p.ids._address = 1
            s.headers._address = 2
            try:
                assert not typed._native_sparse_window_ready(p, 1, 0)  # not ready
                mask.finish_initial()
                assert typed._native_sparse_window_ready(p, 1, 0)
                assert typed._native_sparse_window_ready(p, 4, 0)
                assert typed._native_sparse_window_ready(p, 5, 0)
                assert typed._native_sparse_window_ready(p, 6, 0)
                assert typed._native_sparse_window_ready(p, 7, 0)
                assert typed._native_sparse_window_ready(p, 8, 0)
                assert typed._native_sparse_window_ready(p, 10, 0)
                assert typed._native_sparse_window_ready(p, 11, 0)
                assert not typed._native_sparse_window_ready(p, 1, -1)
                assert not typed._native_sparse_window_ready(p, 9, 0)
                assert typed._native_sparse_window_ready(p, 9, -1)
                p.window_mask = None
                assert not typed._native_sparse_window_ready(p, 1, 0)
                p.window_mask = mask
                s.verify_each = True
                assert not typed._native_sparse_window_ready(p, 1, 0)
                s.verify_each = False
                mask.revoke()
                assert not typed._native_sparse_window_ready(p, 1, 0)
            finally:
                p.ids._address = 0
                s.headers._address = 0
        finally:
            p.close()
    finally:
        f.close()


@pytest.mark.parametrize("denial", ("invalid_scan", "mask_revoke"))
def test_native_sparse_denial_resumes_ordinary_state_without_losing_prefix(monkeypatch, denial):
    items = [oracle.I("nop"), ""] + _stack_items(1) + [oracle.I("nop")] + _stack_items(1)
    outputs = []
    exact_scan = typed._native_next_peephole_candidate
    calls = []
    for sparse in (False, True):
        f, s, span, _ = oracle._fixture(items, owned=True)
        try:
            s.require_complete(f.records, len(f.symbol_names))
            mask = NecessaryWindowMask()
            mask.finish_initial()
            if denial == "mask_revoke":
                original_note = mask.note_edit
                def revoke_after_note(start, end):
                    original_note(start, end)
                    mask.revoke()
                monkeypatch.setattr(mask, "note_edit", revoke_after_note)
            monkeypatch.setattr(typed, "_native_sparse_window_ready", lambda p, mode, retained: sparse)
            def scan(ids, headers, start, mode):
                calls.append(start)
                if denial == "invalid_scan":
                    return -1
                model = _RawModel(ids._values, headers._values)
                model.bind(monkeypatch)
                return exact_scan(model.ids, model.headers, start, mode)
            monkeypatch.setattr(typed, "_native_next_peephole_candidate", scan)
            result = typed._run(f, s, span, 1, window_mask=mask)
            outputs.append((oracle._ids(f, result), list(f.records._values),
                            list(s.headers._values), list(s.tokens._values)))
        finally:
            f.close()
    assert calls == [0]  # never reuse a denied or revoked authority
    assert outputs[0] == outputs[1]


def _native_raw_helper_source():
    import ast
    from pathlib import Path
    source = Path(typed.__file__).read_text(encoding="utf-8")
    lines = source.splitlines()
    body = []
    for node in ast.parse(source).body:
        take = isinstance(node, ast.FunctionDef) and node.name in ("_native_next_peephole_candidate", "_native_next_peephole_label", "_native_next_scratch_move", "_native_initial_window_state")
        if isinstance(node, ast.Assign):
            take = any(isinstance(t, ast.Name) and t.id.startswith("_NATIVE_")
                       for t in node.targets)
        if take:
            body.append("\n".join(lines[node.lineno-1:node.end_lineno]))
    return '''from __future__ import annotations
import sys
from pcc import i64
from pcc.backend import self_backend_aarch64_semantics as sem
from pcc.backend.self_backend_value_arena import CompilerIntArena, CompilerInt4
from pcc.unsafe import int_to_ptr, load_i64
EMISSION_RECORD_LABEL = -1
EMISSION_RECORD_MEMORY_PAIR_BARRIER = -2
EMISSION_RECORD_EMPTY = -3
EMISSION_RECORD_DIRECTIVE = -4
ZERO_TEST = 1
CSET_BRANCH = 2
SIGN_LOAD = 4
TLV_CALL = 8
''' + "\n\n".join(body) + '''


def add_header(headers: CompilerIntArena, opcode: int) -> int:
    record_id: int = len(headers) // 4
    headers.append4(opcode, 0, 0, 0)
    return record_id


def main() -> int:
    if sys.implementation.name != "pcc":
        print(10)
        return 10
    ids = CompilerIntArena(1)
    headers = CompilerIntArena(4)
    try:
        if ids._address == 0 or headers._address == 0:
            print(11)
            return 11
        event = add_header(headers, 0)
        stur = add_header(headers, _NATIVE_STUR)
        ldur = add_header(headers, _NATIVE_LDUR)
        movz = add_header(headers, _NATIVE_MOVZ)
        storeb = add_header(headers, _NATIVE_STRB)
        cset = add_header(headers, _NATIVE_CSET)
        sturb = add_header(headers, _NATIVE_STURB)
        and_op = add_header(headers, _NATIVE_AND)
        cbnz = add_header(headers, _NATIVE_CBNZ)
        mov = add_header(headers, _NATIVE_MOV)
        cmp = add_header(headers, _NATIVE_CMP)
        add = add_header(headers, _NATIVE_ADD)
        ids.append(event)
        ids.append(stur)
        ids.append(ldur)
        ids.append(event)
        ids.append(stur)
        ids.append(ldur)
        ids.append(ldur)
        ids.append(movz)
        ids.append(storeb)
        ids.append(cset)
        ids.append(sturb)
        ids.append(and_op)
        ids.append(cbnz)
        if _native_next_peephole_candidate(ids, headers, 0, 1) != 1:
            print(12)
            return 12
        if _native_next_peephole_candidate(ids, headers, 0, 2) != 4:
            print(13)
            return 13
        if _native_next_peephole_candidate(ids, headers, 0, 3) != 7:
            print(14)
            return 14
        if _native_next_peephole_candidate(ids, headers, 0, 12) != 9:
            print(15)
            return 15
        ids.append(mov)
        ids.append(storeb)
        ids.append(movz)
        ids.append(cmp)
        if _native_next_peephole_candidate(ids, headers, 0, 4) != 13:
            print(21)
            return 21
        if _native_next_peephole_candidate(ids, headers, 0, 5) != 15:
            print(22)
            return 22
        ids.append(mov)
        ids.append(cmp)
        ids.append(mov)
        ids.append(cbnz)
        ids.append(mov)
        ids.append(add)
        ids.append(mov)
        ids.append(mov)
        if _native_next_peephole_candidate(ids, headers, 0, 6) != 17:
            print(23)
            return 23
        if _native_next_peephole_candidate(ids, headers, 0, 7) != 19:
            print(24)
            return 24
        if _native_next_peephole_candidate(ids, headers, 0, 8) != 21:
            print(25)
            return 25
        if _native_next_peephole_candidate(ids, headers, 0, 10) != 23:
            print(26)
            return 26
        if (_native_next_scratch_move(ids, headers, 0) != 13
                or _native_next_scratch_move(ids, headers, 24) != 24
                or _native_next_scratch_move(ids, headers, 25) != 25):
            return 29
        # Grow both actual raw owners. Scanner must reacquire addresses.
        i: int = 0
        while i < 1024:
            ids.append(event)
            add_header(headers, 0)
            i += 1
        ids.append(cset)
        ids.append(sturb)
        ids.append(and_op)
        ids.append(cbnz)
        if _native_next_peephole_candidate(ids, headers, 25, 12) != 1049:
            print(16)
            return 16
        ids.append(movz)
        ids.append(cbnz)
        if _native_next_peephole_candidate(ids, headers, 0, 11) != 1053:
            return 41
        if _native_next_peephole_candidate(ids, headers, 0, 99) != -1:
            print(17)
            return 17
        ids.clear()
        ids.append(cset)
        ids.append(sturb)
        ids.append(and_op)
        ids.append(len(headers) // 4)  # invalid header ID
        if _native_next_peephole_candidate(ids, headers, 0, 12) != -1:
            print(18)
            return 18
        ids.set_unchecked(3, -1)
        if _native_next_peephole_candidate(ids, headers, 0, 12) != -1:
            print(19)
            return 19
        if len(ids) != 4 or ids.get_unchecked(0) != cset:
            print(20)
            return 20
        records = CompilerIntArena()
        try:
            records.append4(0, 0, 0, 0)
            records.append4(1, EMISSION_RECORD_LABEL, 0, 0)
            records.append4(0, -2, 0, 0)
            ids.clear()
            ids.append(2)
            ids.append(0)
            ids.append(1)
            ids.append(1)
            if (_native_next_peephole_label(ids, records, 0) != 2
                    or _native_next_peephole_label(ids, records, 3) != 3
                    or _native_next_peephole_label(ids, records, 4) != 4):
                return 27
            ids.set_unchecked(0, -1)
            if _native_next_peephole_label(ids, records, 0) != -1:
                return 28
        finally:
            records.close()
        initial_records = CompilerIntArena()
        initial_tokens = CompilerIntArena()
        try:
            ids.clear()
            headers.clear()
            codes: list[int] = [_NATIVE_MOVZ, _NATIVE_CBZ,
                _NATIVE_CMP, _NATIVE_CSET, _NATIVE_STURB, _NATIVE_CBNZ,
                _NATIVE_LDR, _NATIVE_SXTW,
                _NATIVE_ADRP, _NATIVE_ADD, _NATIVE_LDR, _NATIVE_BLR]
            j: int = 0
            while j < len(codes):
                ids.append(j)
                initial_records.append4(0, 1, 0, -1)
                headers.append4(codes[j], _NATIVE_FORM_CANONICAL, 0, 0)
                j += 1
            state: CompilerInt4 = _native_initial_window_state(ids, initial_records, headers, initial_tokens)
            if (state.first != 15 or state.second != _NATIVE_BLR
                    or state.third != _NATIVE_LDR or state.fourth != _NATIVE_ADD):
                return 30
            headers.set_unchecked(1, 0)
            state = _native_initial_window_state(ids, initial_records, headers, initial_tokens)
            if state.first != -1:
                return 31
        finally:
            initial_tokens.close()
            initial_records.close()
        print(42)
        return 0
    finally:
        headers.close()
        ids.close()

main()
'''


@pytest.mark.integration
def test_owned_native_raw_window_helper(tmp_path, threaded_pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python_multi
    from pcc.backend import self_backend_value_arena as arena
    import os
    import subprocess
    source = tmp_path / "native_window.py"
    source.write_text(_native_raw_helper_source(), encoding="utf-8")
    binary = tmp_path / ("native_window.exe" if os.name == "nt" else "native_window")
    # The synthetic entry lives outside the repository. Explicitly admit the
    # actual arena and semantic providers, rooted in their ordinary source
    # tree, rather than silently lowering pcc.backend to a dynamic import.
    compile_python_multi([str(arena.__file__), str(sem.__file__), str(source)], str(binary),
                         module_names=["pcc.backend.self_backend_value_arena",
                                       "pcc.backend.self_backend_aarch64_semantics",
                                       "native_window"], entry_module="native_window",
                         backend="self", ir_scaffold_mode="on", recursive_stdlib=True,
                         runtime_archive=str(threaded_pcc_runtime_archive))
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout) == (0, "42\n"), run.stderr


def test_native_identity_label_scan_live_order_and_denial(monkeypatch):
    model = _RawModel([3, 1, 0, 2, 1], [
        0, 0, 0, 0, 11, -1, 0, 0, 0, -2, 0, 0, 12, -1, 0, 0,
    ])
    model.bind(monkeypatch)
    for start, expected in enumerate((0, 1, 4, 4, 4, 5)):
        assert typed._native_next_peephole_label(model.ids, model.headers, start) == expected
    model.buffers[100][2] = -1
    assert typed._native_next_peephole_label(model.ids, model.headers, 2) == -1
    model.buffers[100][2] = 4
    assert typed._native_next_peephole_label(model.ids, model.headers, 2) == -1
    model.headers._length -= 1
    model.loads.clear()
    assert typed._native_next_peephole_label(model.ids, model.headers, 0) == -1
    assert not model.loads


@pytest.mark.parametrize("deny", (False, True))
def test_native_identity_uses_exact_label_check_and_retains_snapshot(monkeypatch, deny):
    I, R, A, C, S = oracle.I, oracle.R, oracle.A, oracle.C, oracle.S
    shape = [I("cmp", R("w9"), R("w10")), I("cset", R("w9"), C("eq")),
             I("sturb", R("w9"), A()), I("b.ne", S())]
    items = shape + ["_one:"] + shape + ["L_local:", "", ".note",
             "_two:", I("ldurb", R("w10"), A())] + shape
    exact_scan = typed._native_next_peephole_label
    outputs = []
    scans = []
    for private in (False, True):
        f, s, span, _ = oracle._fixture(items, owned=True)
        try:
            s.require_complete(f.records, len(f.symbol_names))
            mask = NecessaryWindowMask()
            mask.finish_initial()
            monkeypatch.setattr(typed, "_native_identity_label_ready", lambda p: private)
            def scan(ids, records, start):
                scans.append(start)
                if deny:
                    return -1
                model = _RawModel(ids._values, records._values)
                model.bind(monkeypatch)
                return exact_scan(model.ids, model.headers, start)
            monkeypatch.setattr(typed, "_native_next_peephole_label", scan)
            old = oracle._ids(f, span)
            owner = f.spans
            result = typed._run(f, s, span, 14, window_mask=mask)
            assert result.first != span.first and result.second == span.second
            assert f.spans is owner and oracle._ids(f, span) == old
            assert oracle._ids(f, result) == old
            outputs.append((oracle._ids(f, result), list(f.records._values),
                            list(s.headers._values), list(s.tokens._values), list(f.symbol_names)))
        finally:
            f.close()
    assert (scans == [0] if deny else len(scans) > 1)
    assert outputs[0] == outputs[1]


@pytest.mark.parametrize("private", (False, True))
def test_native_identity_preserves_bad_live_label_error(monkeypatch, private):
    f, s, span, _ = oracle._fixture(["_one:", oracle.I("nop")], owned=True)
    exact_scan = typed._native_next_peephole_label
    try:
        s.require_complete(f.records, len(f.symbol_names))
        mask = NecessaryWindowMask()
        mask.finish_initial()
        f.records.set_unchecked(0, len(f.symbol_names))
        monkeypatch.setattr(typed, "_native_identity_label_ready", lambda p: private)
        def scan(ids, records, start):
            model = _RawModel(ids._values, records._values)
            model.bind(monkeypatch)
            return exact_scan(model.ids, model.headers, start)
        monkeypatch.setattr(typed, "_native_next_peephole_label", scan)
        with pytest.raises(IndexError):
            typed._run(f, s, span, 14, window_mask=mask)
    finally:
        f.close()


def test_native_identity_rejects_root_count_or_replaced_root(monkeypatch):
    f, s, span, _ = oracle._fixture(["_one:", oracle.I("nop")], owned=True)
    try:
        s.require_complete(f.records, len(f.symbol_names))
        p = typed._Pass(f, s, span)
        try:
            monkeypatch.setattr(typed, "_native_next_peephole_label", lambda ids, records, start: len(ids))
            header = f.spans._root(span)
            f.spans.spans.set2_unchecked(span.first * 2, header.first, header.second + 1)
            assert not typed._native_identity_labels_unchanged(p, span)
            f.spans.spans.set2_unchecked(span.first * 2, header.first, header.second)
            def mutate(ids, records, start):
                f.spans.spans.set2_unchecked(span.first * 2, -1, header.second)
                return len(ids)
            monkeypatch.setattr(typed, "_native_next_peephole_label", mutate)
            assert not typed._native_identity_labels_unchanged(p, span)
            f.spans.spans.set2_unchecked(span.first * 2, header.first, header.second)
            assert not typed._native_identity_label_ready(p)  # public/host
        finally:
            p.close()
    finally:
        f.close()


def test_native_identity_owner_gate_and_revocation_are_fail_closed():
    f, s, span, _ = oracle._fixture(["_one:", oracle.I("nop")], owned=True)
    try:
        s.require_complete(f.records, len(f.symbol_names))
        mask = NecessaryWindowMask()
        p = typed._Pass(f, s, span, mask)
        try:
            assert not typed._native_identity_label_ready(p)
            # Storage admission model only: never dereference sentinels.
            p.ids._address = 1
            f.records._address = 2
            try:
                assert not typed._native_identity_label_ready(p)  # not ready
                mask.finish_initial()
                assert typed._native_identity_label_ready(p)
                mask.dirty.append(0)
                assert not typed._native_identity_label_ready(p)
                mask.dirty.clear()
                old_owner = f.spans
                f.spans = SimpleNamespace()
                try:
                    assert not typed._native_identity_label_ready(p)
                finally:
                    f.spans = old_owner
                p.window_mask = None
                assert not typed._native_identity_label_ready(p)
                p.window_mask = mask
                s.verify_each = True
                assert not typed._native_identity_label_ready(p)
                s.verify_each = False
                from pcc.backend.indexed_phase_timing import ModulePhaseTiming
                timer = ModulePhaseTiming("public-observer")
                assert typed._observe_window_mask(mask, timer) is None
                assert not mask.valid and not typed._native_identity_label_ready(p)
            finally:
                p.ids._address = 0
                f.records._address = 0
        finally:
            p.close()
    finally:
        f.close()


def test_public_identity_retains_inventory_and_mutable_label_callback(monkeypatch):
    I, R, A, C, S = oracle.I, oracle.R, oracle.A, oracle.C, oracle.S
    items = ["_one:", I("cmp", R("w9"), R("w10")), I("cset", R("w9"), C("eq")),
             I("sturb", R("w9"), A()), I("b.ne", S()), "_two:", I("nop")]
    f, s, span, _ = oracle._fixture(items, owned=True)
    try:
        s.require_complete(f.records, len(f.symbol_names))
        label = typed._Pass.function_label
        calls = []
        def observe(self, rid):
            calls.append(rid)
            # A public callback can mutate a later label without a root
            # publication. Dense original name access must still raise it.
            if len(calls) == 1:
                for i, name in enumerate(f.symbol_names):
                    if name == "_two":
                        f.symbol_names[i] = 7
            return label(self, rid)
        def deny(*args):
            raise AssertionError("public pass must not take private identity scan")
        monkeypatch.setattr(typed._Pass, "function_label", observe)
        monkeypatch.setattr(typed, "_native_identity_labels_unchanged", deny)
        with pytest.raises(AttributeError, match="startswith"):
            typed.drop_dead_cset_branch_stores(f, s, span)
        assert len(calls) > 1
    finally:
        f.close()


@pytest.mark.parametrize("deny", ("none", "after_candidate", "mask_revoke"))
@pytest.mark.parametrize("gap", (False, True))
def test_native_mode9_bulk_skip_preserves_previous_selected_output(monkeypatch, deny, gap):
    I, R, N = oracle.I, oracle.R, oracle.N
    # First record is a mov with no preceding output. Later chained mov
    # candidates inspect the previous selected output, not the preceding
    # source ID. A gap event prevents the original rewrite.
    items = [I("mov", R("x19"), R("x9")), I("nop"), "L_begin:",
             I("movz", R("x9"), N(7)), I("mov", R("x10"), R("x9")),
             I("mov", R("x19"), R("x10")), I("ret")]
    if gap:
        items.insert(4, "")
    items += [I("nop"), I("movz", R("x9"), N(8)), I("mov", R("x19"), R("x9"))]
    exact_scan = typed._native_next_scratch_move
    outputs = []
    calls = []
    for sparse in (False, True):
        f, s, span, _ = oracle._fixture(items, owned=True)
        try:
            s.require_complete(f.records, len(f.symbol_names))
            mask = NecessaryWindowMask()
            mask.finish_initial()
            if sparse and deny == "mask_revoke":
                original_note = mask.note_edit
                def revoke(start, end):
                    original_note(start, end)
                    mask.revoke()
                monkeypatch.setattr(mask, "note_edit", revoke)
            monkeypatch.setattr(typed, "_native_sparse_window_ready", lambda p, mode, retained: sparse)
            def scan(ids, headers, start):
                calls.append(start)
                if deny == "after_candidate" and len(calls) == 3:
                    return -1
                model = _RawModel(ids._values, headers._values)
                model.bind(monkeypatch)
                return exact_scan(model.ids, model.headers, start)
            monkeypatch.setattr(typed, "_native_next_scratch_move", scan)
            original = oracle._ids(f, span)
            result = typed._run(f, s, span, 9, window_mask=mask)
            assert oracle._ids(f, span) == original
            s.require_complete(f.records, len(f.symbol_names))
            selected = oracle._ids(f, result)
            assert len(selected) < len(original)
            if sparse and deny == "mask_revoke":
                assert not mask.valid
            outputs.append((selected, list(f.records._values),
                            list(s.headers._values), list(s.tokens._values), list(f.symbol_names)))
        finally:
            f.close()
    assert calls and calls[0] == 0
    if deny == "after_candidate":
        assert len(calls) == 3
    assert outputs[0] == outputs[1]


def test_public_mode9_keeps_dense_callback_observation(monkeypatch):
    I, R, N = oracle.I, oracle.R, oracle.N
    items = [I("nop"), I("movz", R("x9"), N(7)),
             I("mov", R("x19"), R("x9")), I("ret")]
    f, s, span, _ = oracle._fixture(items, owned=True)
    try:
        s.require_complete(f.records, len(f.symbol_names))
        calls = []
        move = typed._Pass.move
        def observed(self, rid):
            calls.append(rid)
            return move(self, rid)
        def deny(*args):
            raise AssertionError("public route must not use private scanner")
        monkeypatch.setattr(typed._Pass, "move", observed)
        monkeypatch.setattr(typed, "_native_next_scratch_move", deny)
        original = oracle._ids(f, span)
        result = typed.fold_scratch_def_into_move(f, s, span)
        assert oracle._ids(f, span) == original
        assert len(oracle._ids(f, result)) < len(original)
        assert calls == original
    finally:
        f.close()


class _RawInitialModel(_RawModel):
    def __init__(self, names, live_ids=None):
        words = []
        recordings = []
        source = list(names)
        for name in source:
            if name == "event":
                recordings.extend((0, typed.EMISSION_RECORD_EMPTY, 0, -1))
                words.extend((0, 0, 0, 0))
            else:
                recordings.extend((0, 1, 0, -1))
                words.extend((_op(name), sem.FORM_CANONICAL, 0, 1))
        super().__init__(list(range(len(source))) if live_ids is None else live_ids, words)
        self.buffers[300] = recordings
        self.buffers[400] = [sem.TOKEN_REGISTER, 0, 0, 0]
        self.records = self._arena(300)
        self.tokens = self._arena(400)

    def state(self):
        r = typed._native_initial_window_state(self.ids, self.records, self.headers, self.tokens)
        return (r.first, r.second, r.third, r.fourth)


@pytest.mark.parametrize("alphabet,width", [
    (("event", "movz", "cbz", "cbnz"), 3),
    (("event", "cmp", "cset", "sturb", "cbnz"), 4),
    (("event", "fcmp", "cset", "sturb", "cbz"), 4),
    (("event", "ldr", "ldur", "sxtw"), 3),
    (("event", "adrp", "add", "ldr", "blr"), 4),
])
def test_native_initial_window_state_exact_order_and_mask(monkeypatch, alphabet, width):
    for seq in product(alphabet, repeat=width):
        # Reverse creation order, duplicate some live IDs and include
        # event gaps. This is ordered live input, not arena append order.
        names = tuple(reversed(seq))
        order = list(reversed(range(width))) + [width - 1]
        model = _RawInitialModel(names, order)
        model.bind(monkeypatch)
        expected = NecessaryWindowMask()
        for i in order:
            expected.observe_initial(_op(names[i]))
        assert model.state() == (expected.possible, expected.prior1,
                                 expected.prior2, expected.prior3), (seq, order)


@pytest.mark.parametrize("kind", ("bad_id", "negative_id", "record_truncated",
    "header_truncated", "token_truncated", "bad_opcode", "unproven_opcode", "bad_form",
    "negative_first", "negative_length", "past_end", "overflow_length",
    "bad_event", "event_header", "closed", "capacity", "address"))
def test_native_initial_window_state_denies_malformed_transactionally(monkeypatch, kind):
    model = _RawInitialModel(("movz", "cbz", "event", "nop"))
    if kind == "bad_id":
        model.buffers[100][-1] = 4
    elif kind == "negative_id":
        model.buffers[100][-1] = -1
    elif kind == "record_truncated":
        model.records._length -= 1
    elif kind == "header_truncated":
        model.headers._length -= 1
    elif kind == "token_truncated":
        model.tokens._length -= 1
    elif kind == "bad_opcode":
        model.buffers[200][12] = len(sem.OPCODE_NAMES)
    elif kind == "unproven_opcode":
        model.buffers[200][12] = 0
    elif kind == "bad_form":
        model.buffers[200][13] = 0
    elif kind == "negative_first":
        model.buffers[200][14] = -1
    elif kind == "negative_length":
        model.buffers[200][15] = -1
    elif kind == "past_end":
        model.buffers[200][14] = 2
    elif kind == "overflow_length":
        model.buffers[200][14] = 1
        model.buffers[200][15] = 0x7FFFFFFFFFFFFFFF
    elif kind == "bad_event":
        model.buffers[300][9] = -99
    elif kind == "event_header":
        model.buffers[200][8] = _op("movz")
    elif kind == "closed":
        model.tokens._closed = True
    elif kind == "capacity":
        model.headers._capacity = 0
    elif kind == "address":
        model.records._address = 0
    model.bind(monkeypatch)
    # A denied late scan must not publish an earlier positive ZERO_TEST bit.
    assert model.state() == (-1, -1, -1, -1)


def test_native_initial_window_gate_requires_private_complete_owner():
    f, s, span, _ = oracle._fixture([oracle.I("nop")], owned=True)
    try:
        s.require_complete(f.records, len(f.symbol_names))
        mask = NecessaryWindowMask()
        ids = CompilerIntArena()
        try:
            f.copy_record_ids(span, ids)
            count = len(f.records) // 4
            assert not typed._native_initial_window_ready(f, s, ids, mask, count)
            ids._address = 1  # storage admission model only; never dereference
            try:
                assert typed._native_initial_window_ready(f, s, ids, mask, count)
                assert not typed._native_initial_window_ready(f, s, ids, mask, count+1)
                s.complete_symbols += 1
                assert not typed._native_initial_window_ready(f, s, ids, mask, count)
                s.complete_symbols -= 1
                s.verify_each = True
                assert not typed._native_initial_window_ready(f, s, ids, mask, count)
                s.verify_each = False
                mask.prior1 = 0
                assert not typed._native_initial_window_ready(f, s, ids, mask, count)
                mask.prior1 = -1
                mask.dirty.append(0)
                assert not typed._native_initial_window_ready(f, s, ids, mask, count)
                mask.dirty.clear()
                mask.finish_initial()
                assert not typed._native_initial_window_ready(f, s, ids, mask, count)
                mask.revoke()
                assert not typed._native_initial_window_ready(f, s, ids, mask, count)
            finally:
                ids._address = 0
        finally:
            ids.close()
    finally:
        f.close()


@pytest.mark.parametrize("malformed", ("form", "token_symbol", "event_header"))
def test_initial_full_producer_validation_precedes_private_scalar_scan(monkeypatch, malformed):
    f, s, span, _ = oracle._fixture(["L_here:", oracle.I("b", oracle.S("L_here"))], owned=True)
    try:
        # Corrupt actual producer provenance before its require_complete.
        if malformed == "form":
            s.headers.set_unchecked(5, 0)
        elif malformed == "token_symbol":
            s.tokens.set_unchecked(1, len(f.symbol_names))
        else:
            s.headers.set_unchecked(0, _op("movz"))
        def denied(*args):
            raise AssertionError("full producer validation must happen first")
        monkeypatch.setattr(typed, "_native_initial_window_state", denied)
        with pytest.raises(oracle.enc.EncodeError):
            typed._run_aarch64_typed_peepholes(f, s, span, window_mask=NecessaryWindowMask())
    finally:
        f.close()


def test_public_initial_validation_retains_header_observer(monkeypatch):
    f, s, span, _ = oracle._fixture([oracle.I("nop"), oracle.I("nop")], owned=True)
    try:
        calls = []
        require = sem.AArch64InstructionSemantics.require_header
        def seen(self, rid):
            calls.append(rid)
            return require(self, rid)
        def denied(*args):
            raise AssertionError("public validation must not use private scalar scan")
        monkeypatch.setattr(sem.AArch64InstructionSemantics, "require_header", seen)
        monkeypatch.setattr(typed, "_native_initial_window_state", denied)
        ids = oracle._ids(f, span)
        result = typed.forward_adjacent_stack_store_load(f, s, span)
        assert oracle._ids(f, result) == ids
        assert calls[:len(ids)] == ids
    finally:
        f.close()
