import pytest
from pcc.backend import self_backend_aarch64_host_flat_sequence as flat
from pcc.backend import self_backend_aarch64_semantics as sem
from pcc.backend.arm64_encode import EncodeError
from pcc.backend.self_backend_aarch64_fragments import AArch64EmissionFragments


def build(packed):
    f=AArch64EmissionFragments(capture_semantics=True)
    if packed:
        assert flat.initialize_private_packed_lanes(f)
    span=f.new_fragment()
    f.append_label(span,'L_one')
    f.append_move(span,'x0','x1')
    f.append_call(span,'_callee')
    f.append_memory(span,'str','x2','x29',0)
    return f,span


def validate(f):
    s=f.semantics
    try:
        s.require_complete(f.records,len(f.symbol_names))
        return ('ok',s.complete_records,s.complete_symbols)
    except EncodeError as e:
        return ('error',str(e),s.complete_records,s.complete_symbols)


@pytest.mark.parametrize('mutation',['none','bad_opcode','bad_form','bad_first','bad_count','bad_symbol','event_header','truncated_header','truncated_records','truncated_tokens','zero_prefix','new_suffix','old_prefix_mutation'])
def test_packed_complete_matches_checked(mutation):
    results=[]
    for packed in [False,True]:
        f,span=build(packed);s=f.semantics
        try:
            if packed:
                # This exact helper is introduced by the candidate. The
                # fixture first verifies ordinary semantics on baseline.
                assert callable(flat.require_complete_packed_host)
            if mutation in ('new_suffix','old_prefix_mutation'):
                assert validate(f)[0]=='ok'
                f.append_move(span,'x2','x3')
            if mutation=='bad_opcode':s.headers.set(4,0)
            elif mutation=='bad_form':s.headers.set(5,0)
            elif mutation=='bad_first':s.headers.set(6,-1)
            elif mutation=='bad_count':s.headers.set(7,2**62)
            elif mutation=='bad_symbol':
                raw=s.tokens._values
                symbol_slot=next(i for i in range(0,len(raw),4) if raw[i]==sem.TOKEN_SYMBOL)
                s.tokens.set(symbol_slot+1,len(f.symbol_names))
            elif mutation=='event_header':s.headers.set(0,1)
            elif mutation=='truncated_header':s.headers.truncate(s.headers._length-1)
            elif mutation=='truncated_records':f.records.truncate(f.records._length-1)
            elif mutation=='truncated_tokens':s.tokens.truncate(s.tokens._length-1)
            elif mutation=='zero_prefix':s.complete_records=0
            elif mutation=='new_suffix':s.headers.set(s.headers._length-4,0)
            elif mutation=='old_prefix_mutation':s.headers.set(4,0)
            results.append(validate(f))
        finally:
            f.close()
    assert results[0]==results[1]


def test_packed_complete_exact_owner_activation_and_callback_denial(monkeypatch):
    f, span = build(True)
    try:
        assert flat.require_complete_packed_host(f.semantics, f.records,
                                                len(f.symbol_names), 0, f.records._length // 4)
        count = f.records._length // 4
        assert f.semantics.complete_records == count
        assert validate(f)[0] == 'ok'
        f.append_move(span, 'x2', 'x3')
        assert validate(f)[0] == 'ok'
        assert f.semantics.complete_records == count + 1
        f.append_move(span, 'x4', 'x5')
        original = sem.AArch64InstructionSemantics.require_header
        calls = []
        def observe(self, record_id):
            calls.append(record_id)
            return original(self, record_id)
        monkeypatch.setattr(sem.AArch64InstructionSemantics, 'require_header', observe)
        assert not flat.require_complete_packed_host(f.semantics, f.records,
                                                    len(f.symbol_names), count + 1, count + 2)
        assert validate(f)[0] == 'ok'
        assert calls == [count + 1]
    finally:
        f.close()


def test_debug_packed_complete_revalidates_old_token():
    f, span = build(True)
    try:
        assert validate(f)[0] == 'ok'
        f.semantics.verify_each = True
        f.semantics.headers.set(4, 0)
        assert not flat.require_complete_packed_host(f.semantics, f.records,
                                                    len(f.symbol_names), 0, f.records._length // 4)
        assert validate(f)[0] == 'error'
    finally:
        f.close()


def test_packed_complete_lane_callback_retains_projection(monkeypatch):
    f, span = build(True)
    try:
        calls = []
        original = flat.PackedHostLane.__getitem__
        def observe(self, index):
            calls.append(index)
            return original(self, index)
        monkeypatch.setattr(flat.PackedHostLane, '__getitem__', observe)
        assert not flat.require_complete_packed_host(f.semantics, f.records,
                                                    len(f.symbol_names), 0, f.records._length // 4)
        assert validate(f)[0] == 'ok'
        assert calls
    finally:
        f.close()


def test_packed_complete_box_constructor_retains_projection(monkeypatch):
    f, span = build(True)
    try:
        from pcc.backend.self_backend_value_arena import CompilerInt4
        calls = []
        original = CompilerInt4.__init__
        def observe(self, *args):
            calls.append(args)
            return original(self, *args)
        monkeypatch.setattr(CompilerInt4, '__init__', observe)
        assert not flat.require_complete_packed_host(f.semantics, f.records,
                                                    len(f.symbol_names), 0, f.records._length // 4)
        assert validate(f)[0] == 'ok'
        assert calls
    finally:
        f.close()


def test_packed_complete_custom_records_uses_checked_callbacks_once():
    from pcc.backend.self_backend_value_arena import CompilerIntArena
    class ObservedArena(CompilerIntArena):
        def __init__(self, source):
            super().__init__()
            self.extend_list(source.diagnostic_values())
            self.calls = 0
        def __len__(self):
            self.calls += 1
            return super().__len__()
    checked, _ = build(False)
    packed, _ = build(True)
    try:
        counts = []
        for f in (checked, packed):
            records = ObservedArena(f.records)
            try:
                f.semantics.require_complete(records, len(f.symbol_names))
                counts.append(records.calls)
            finally:
                records.close()
        assert counts[0] == counts[1] and counts[0] > 0
    finally:
        checked.close()
        packed.close()


def test_packed_complete_custom_symbol_count_uses_checked_callbacks_once():
    class ObservedCount(int):
        def __new__(cls, value):
            result = super().__new__(cls, value)
            result.calls = []
            return result
        def __lt__(self, other):
            self.calls.append(('lt', other))
            return super().__lt__(other)
        def __ge__(self, other):
            self.calls.append(('ge', other))
            return super().__ge__(other)
    results = []
    for packed in (False, True):
        f, _ = build(packed)
        try:
            count = ObservedCount(len(f.symbol_names))
            f.semantics.require_complete(f.records, count)
            results.append(count.calls)
        finally:
            f.close()
    assert results[0] == results[1] and results[0]
