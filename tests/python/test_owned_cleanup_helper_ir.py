"""Actual helper ABI, caller cleanup shape and precise root-state verification."""
from pathlib import Path
import re

import pytest

from pcc.backend.self_backend_call_flags import classify_call_flags
from pcc.backend.self_backend_precise_stackmaps import build_stack_map_plans
from pcc.backend.self_backend_prepare import prepare_module_for_target
from pcc.backend.self_backend_x86_64_linux import _aggregate_returned_indirect
from pcc.frontends.python.codegen.ownership_lowering import OwnershipLoweringMixin
from pcc.frontends.python.codegen.private_frame_scopes import record_private_root_address
from pcc.frontends.python.codegen.runtime_abi import declare_runtime
from pcc.frontends.python.owned_runtime_build import _compile_runtime_module, runtime_modules
from pcc.ir.compat import ir
from tests.owned_ir_validation import verify_ir_text
from tests.python.test_slot_call_cleanup_reuse import setup_roots, IdentityOnly
from tests.python.test_slot_call_lexical_roots import _emit

ROOT = Path(__file__).resolve().parents[2]
ROOT_HELPER = 'py_cleanup_one_root_preserving_exception'
TWO_ROOT_HELPER = 'py_cleanup_two_roots_preserving_exception'
ROOT_HELPERS = {
    ROOT_HELPER: ('slot',),
    TWO_ROOT_HELPER: ('first', 'second'),
    'py_cleanup_three_roots_preserving_exception': ('first', 'second', 'third'),
    'py_cleanup_four_roots_preserving_exception': ('first', 'second', 'third', 'fourth'),
    'py_cleanup_five_roots_preserving_exception': ('first', 'second', 'third', 'fourth', 'fifth'),
}
FRAME_SUFFIXES = ('', '_local', '_mapped', '_local_mapped')


def _lifo_calls(text, operation):
    prefix = 'pcc_gc_frame_' + operation + '_lifo'
    calls = re.findall(r'\bcall\b[^\n]*@(' + prefix + r'[\w]*)\(([^\n]*)\)', text)
    parsed = []
    for symbol, arguments in calls:
        assert symbol in {prefix + suffix for suffix in FRAME_SUFFIXES}
        signature = r'ptr ([%@][\w.]+)'
        if operation == 'enter':
            signature += r', ptr ([%@][\w.]+)'
        match = re.fullmatch(signature, arguments)
        assert match, (symbol, arguments)
        parsed.append((symbol, match.groups()))
    return parsed


def _slot_resolver(text):
    aliases = dict(re.findall(r'(%[\w.]+) = bitcast ptr ([%@][\w.]+) to ptr', text))

    def resolve(value):
        seen = set()
        while value in aliases:
            assert value not in seen, 'cyclic root alias'
            seen.add(value)
            value = aliases[value]
        return value

    return resolve


class FrameABIModel(OwnershipLoweringMixin):
    """Use real frame emitters, runtime declarations and IR for every ABI."""

    def __init__(self, mapped):
        self.module = ir.Module('helper_frame_abi')
        self.current_function = ir.Function(
            self.module, ir.FunctionType(ir.VoidType(), []), 'frame_probe',
        )
        self.builder = ir.IRBuilder(self.current_function.append_basic_block('entry'))
        self.runtime = declare_runtime(self.module)
        self._precise_stack_frames_mapped = mapped
        self._python_library = True

    def _fresh(self, name):
        return name


def _assert_real_frame_abi_calls():
    for mapped in (False, True):
        for private in (False, True):
            model = FrameABIModel(mapped)
            pointer = ir.IntType(8).as_pointer()
            slot = model.builder.alloca(pointer, name='root')
            model.builder.store(ir.Constant(pointer, None), slot)
            if private:
                record_private_root_address(model, slot, 1)
            frame_map = model._gc_one_slot_frame_map()
            model._emit_current_gc_frame_enter_lifo(frame_map, slot)
            model._emit_gc_frame_leave_lifo_for_slot(slot)
            model.builder.ret_void()
            text = model.current_function.render()
            resolve = _slot_resolver(text)
            suffix = ('_local' if private else '') + ('_mapped' if mapped else '')
            enters = _lifo_calls(text, 'enter')
            leaves = _lifo_calls(text, 'leave')
            assert len(enters) == len(leaves) == 1
            assert enters[0][0] == 'pcc_gc_frame_enter_lifo' + suffix
            assert leaves[0][0] == 'pcc_gc_frame_leave_lifo' + suffix
            assert tuple(map(resolve, enters[0][1])) == (str(frame_map), str(slot))
            assert tuple(map(resolve, leaves[0][1])) == (str(slot),)
            verify_stackmaps(str(model.module))
            with pytest.raises(AssertionError):
                _lifo_calls(text.replace(leaves[0][0], leaves[0][0] + '_unknown'), 'leave')
            with pytest.raises(AssertionError):
                _lifo_calls('call void @' + enters[0][0] + '(ptr %root)', 'enter')


def verify_stackmaps(text):
    verify_ir_text(text)
    prepared = prepare_module_for_target(text, aggregate_returned_indirect=_aggregate_returned_indirect)
    plans = build_stack_map_plans(prepared.functions, prepared.globals_, target='x86_64-linux')
    assert len(plans) == len(prepared.functions)


def test_nonfinal_guard_reaches_the_existing_root_store_without_a_poll(tmp_path):
    output = tmp_path / 'obj.ll'
    _compile_runtime_module('py_obj', str(ROOT / 'pcc/runtime/py/py_obj.py'),
                            str(output), 'x86_64-unknown-linux-gnu')
    text = output.read_text()
    match = re.search(r'^define[^\n]*i64 @pcc_gc_try_clear_nonfinal_root\(ptr %slot\)[^\n]*\{\n(.*?)^}',
                      text, re.M | re.S)
    assert match
    body = match.group(1)
    assert re.findall(r'\bcall\b[^\n]*?@([\w.]+)\(', body) == ['pcc_gc_counts_alone', 'pcc_gc_store_root']
    reads = list(re.finditer(r'load ptr, ptr (%[\w.]+)', body))
    assert len(reads) == 1 and reads[0].start() > body.index('@pcc_gc_counts_alone(')
    address = reads[0].group(1)
    if address != '%slot':
        assert f'{address} = getelementptr i8, ptr %slot, i64 0\n' in body[:reads[0].start()]
    assert body.count('@pcc_gc_store_root(ptr %slot, ptr null)') == 1
    assert 'store ptr' not in body and 'store i64' not in body


@pytest.mark.parametrize('threads', ['0', '1'])
def test_actual_runtime_helper_abi_and_synchronous_body(tmp_path, monkeypatch, threads):
    monkeypatch.setenv('PCC_WITH_THREADS', threads)
    output = tmp_path / 'cleanup.ll'
    if threads == '0':
        with pytest.raises(ValueError, match='single-thread runtime was removed'):
            _compile_runtime_module('py_cleanup_runtime', str(ROOT / 'pcc/runtime/py/py_cleanup_runtime.py'),
                                    str(output), 'x86_64-unknown-linux-gnu')
        assert not output.exists()
        with pytest.raises(ValueError, match='single-thread runtime kernel was removed'):
            runtime_modules(str(ROOT / 'pcc/runtime'), 'x86_64-unknown-linux-gnu', threads=False)
        assert __import__('os').environ['PCC_WITH_THREADS'] == threads
        return
    _compile_runtime_module('py_cleanup_runtime', str(ROOT / 'pcc/runtime/py/py_cleanup_runtime.py'),
                            str(output), 'x86_64-unknown-linux-gnu')
    text = output.read_text()
    verify_stackmaps(text)
    for name, owners in ROOT_HELPERS.items():
        signature = ', '.join('ptr %' + owner for owner in owners)
        disposal = ['pcc_gc_store_root'] * len(owners)
        match = re.search(r'^define[^\n]*void @' + name + r'\(' + signature + r'\)[^\n]*\{\n(.*?)^}', text, re.M | re.S)
        assert match
        body = match.group(1)
        calls = re.findall(r'\bcall\b[^\n]*?@([\w.]+)\(', body)
        prefix = []
        protected = body
        if name == ROOT_HELPER:
            prefix = ['pcc_gc_try_clear_nonfinal_root']
            # A success returns immediately. The only other branch reaches
            # the original straight-line exception scope before disposal.
            guard = re.match(
                r'entry:\s+(%[\w.]+) = call i64 \(ptr\) @pcc_gc_try_clear_nonfinal_root\(ptr %slot\)\s+'
                r'(%[\w.]+) = icmp ne i64 \1, 0\s+'
                r'br i1 \2, label %([\w.]+), label %([\w.]+)\s+'
                r'\3:\s+ret void\s+\4:\s+br label %([\w.]+)\s+\5:\s+',
                body,
            )
            assert guard, body
            protected = body[guard.end():]
            assert protected.count('ret void') == 1
        assert calls == prefix + ['pcc_gc_frame_enter_lifo', 'py_tls_exc_swap_slot'] + disposal + [
            'py_clear_exception', 'py_tls_exc_swap_slot', 'pcc_gc_frame_leave_lifo',
        ]
        assert re.findall(r'@pcc_gc_store_root\(ptr (%\w+), ptr null\)', body) == [
            '%' + owner for owner in reversed(owners)
        ]
        assert not re.search(r'load ptr, ptr %(?:' + '|'.join(owners) + r')\b', body)
        assert body.index('store ptr null') < body.index('@pcc_gc_frame_enter_lifo')
        assert 'alloca [8 x i8]' in body
        assert 'br ' not in protected and 'Py_' not in body
        assert 'pcc_thread_' not in body
        # Ordinary safepoint-capable call; never a hidden caller-frame transition.
        assert classify_call_flags(name, False, False) == 0
    assert 'py_cleanup_runtime' in runtime_modules(str(ROOT / 'pcc/runtime'), 'x86_64-unknown-linux-gnu', threads=True)
    assert re.search(r'py_cleanup_runtime.o:.*\n\t[^\n]*PCC_IMPLICIT_THREAD_SAFEPOINTS=0', (ROOT / 'pcc/runtime/Makefile').read_text())
    assert __import__('os').environ['PCC_WITH_THREADS'] == threads


def test_exact_single_shapes_have_no_caller_exception_alloca():
    model, first, second, target = setup_roots()
    model._slot_call_cleanup_block((first,), target)
    assert model.events == [(ROOT_HELPER, (first,)), ('leave', first), ('branch', target)]
    _assert_real_frame_abi_calls()


def test_exact_two_roots_keep_reverse_caller_retirement_visible():
    model, first, second, target = setup_roots()
    model._slot_call_cleanup_block((first, second), target)
    assert model.events == [
        (TWO_ROOT_HELPER, (first, second)),
        ('leave', second), ('leave', first), ('branch', target),
    ]


@pytest.mark.parametrize('annotation,value,error_return', [
    ('int', '17', 'ret ptr null'),
    ('i64', '17', 'ret i64 0'),
    ('float', '1.25', 'ret double 0x0000000000000000'),
    ('None', 'None', 'ret void'),
])
def test_two_root_helper_preserves_exceptional_return_convention(annotation, value, error_return):
    _codegen, text = _emit(
        'from pcc import i64\n'
        'def probe(f, x) -> ' + annotation + ':\n'
        '    f(x)\n    return ' + value + '\n',
    )
    verify_stackmaps(text)
    body = re.search(r'^define[^\n]*@user_lexical_probe\([^\n]*\).*?^}', text, re.M | re.S)[0]
    blocks = dict(re.findall(r'^([\w.]+):\n(.*?)(?=^[\w.]+:|^})', body, re.M | re.S))
    assert '@' + TWO_ROOT_HELPER + '(' in body
    assert blocks['err.finish'].strip().endswith(error_return)


@pytest.mark.parametrize('count', [3, 4, 5])
def test_exact_multi_root_helper_keeps_all_caller_retirements_visible(count):
    model, first, second, target = setup_roots()
    roots = (first, second) + tuple(IdentityOnly() for _ in range(count - 2))
    model._slot_call_root_records.extend((slot, None, True) for slot in roots[2:])
    # The recorder models declarations by name. Real declaration and caller
    # signature/stack-map verification are below, not bypassed by this model.
    name = list(ROOT_HELPERS)[count - 1]
    model.runtime[name] = name
    model._slot_call_cleanup_block(roots, target)
    assert model.events == [(name, roots)] + [
        ('leave', slot) for slot in reversed(roots)
    ] + [('branch', target)]


@pytest.mark.parametrize('shape', [
    'six-roots',
    'flagged', 'non-lifo', 'flagged-first', 'flagged-second',
    'non-lifo-first', 'non-lifo-second',
])
def test_ineligible_shapes_keep_inline_tls_protocol(shape):
    model, first, second, target = setup_roots()
    roots = (first,)
    if shape == 'six-roots':
        roots = (first, second) + tuple(IdentityOnly() for _ in range(4))
        model._slot_call_root_records.extend((slot, None, True) for slot in roots[2:])
    if shape == 'flagged': model._slot_call_root_records[0] = (first, IdentityOnly(), True)
    if shape == 'non-lifo': model._slot_call_root_records[0] = (first, None, False)
    if shape in ('flagged-first', 'flagged-second', 'non-lifo-first', 'non-lifo-second'):
        roots = (first, second)
        index = int(shape.endswith('second'))
        model._slot_call_root_records[index] = (
            roots[index], IdentityOnly() if shape.startswith('flagged') else None,
            shape.startswith('flagged'),
        )
    model._slot_call_cleanup_block(roots, target)
    calls = [event[0] for event in model.events]
    assert calls.count('swap') == 2
    assert not any(helper in calls for helper in ROOT_HELPERS)
    if shape == 'six-roots':
        releases = [event[1][0] for event in model.events if event[0] == 'pcc_gc_store_root']
        assert releases == list(reversed(roots))
        saved = [event[1] for event in model.events if event[0] == 'enter']
        assert len(saved) == 1
        leaves = [event[1] for event in model.events if event[0] == 'leave']
        assert leaves == saved + list(reversed(roots))


@pytest.mark.parametrize('source', [
    'def probe(f, x):\n    if x:\n        return f(x)\n    return f(None)\n',
    'def probe(f, values):\n    for x in values:\n        try:\n            try:\n                f(x)\n            except TypeError:\n                f(None)\n        except ValueError:\n            pass\n',
    'def probe(f, x):\n    try:\n        yield f(x)\n    except ValueError:\n        yield None\n',
])
def test_real_caller_cleanup_root_provenance_and_stackmaps(source):
    _, text = _emit(source)
    verify_stackmaps(text)
    checked = 0
    for function in re.findall(r'^define[^\n]*\{\n.*?^}', text, re.M | re.S):
        resolve = _slot_resolver(function)
        enters = {}
        for symbol, (_frame_map, slot) in _lifo_calls(function, 'enter'):
            enters.setdefault(resolve(slot), set()).add(symbol)
        blocks = re.findall(r'^call.slot.cleanup[^:]*:\n(.*?)(?=^[\w.]+:|^})', function, re.M | re.S)
        for block in blocks:
            checked += 1
            leaves = _lifo_calls(block, 'leave')
            for helper, owner_names in ROOT_HELPERS.items():
                signature = ', '.join(r'ptr (%[\w.]+)' for _ in owner_names)
                if '@' + helper + '(' not in block:
                    continue
                owners = re.search(r'@' + helper + r'\(' + signature + r'\)', block)
                assert owners
                assert [resolve(args[0]) for _symbol, args in leaves] == [
                    resolve(slot) for slot in reversed(owners.groups())
                ]
                for symbol, (slot,) in leaves:
                    assert enters[resolve(slot)] == {symbol.replace('_leave_', '_enter_', 1)}
                    assert block.index('@' + helper) < block.index('@' + symbol)
                assert '@py_tls_exc_swap_slot(' not in block
                assert '@pcc_gc_store_root(' not in block
    assert checked


@pytest.mark.parametrize('count', [3, 4, 5])
def test_actual_multi_root_call_helper_signature_and_retirement(count):
    args = ['arg' + str(i) for i in range(count - 1)]
    # A call borrows plain names. Attributes are new owners, each in a root of its own.
    source = 'def probe(f, ' + ', '.join(args) + '):\n    return f(' + ', '.join(a + '.x' for a in args) + ')\n'
    _, text = _emit(source)
    verify_stackmaps(text)
    helper = list(ROOT_HELPERS)[count - 1]
    body = re.search(r'^define[^\n]*@user_lexical_probe\([^\n]*\).*?^}', text, re.M | re.S)[0]
    resolve = _slot_resolver(body)
    enters = {resolve(slot): symbol for symbol, (_map, slot) in _lifo_calls(body, 'enter')}
    signature = ', '.join(r'ptr (%[\w.]+)' for _ in range(count))
    checks = 0
    for block in re.findall(r'^call.slot.cleanup[^:]*:\n(.*?)(?=^[\w.]+:|^})', body, re.M | re.S):
        if '@' + helper + '(' not in block:
            continue
        checks += 1
        owners = re.search(r'@' + helper + r'\(' + signature + r'\)', block)
        assert owners
        leaves = _lifo_calls(block, 'leave')
        assert [resolve(args[0]) for _symbol, args in leaves] == [
            resolve(slot) for slot in reversed(owners.groups())
        ]
        for symbol, (slot,) in leaves:
            assert enters[resolve(slot)] == symbol.replace('_leave_', '_enter_', 1)
            assert block.index('@' + helper) < block.index('@' + symbol)
        assert '@py_tls_exc_swap_slot(' not in block
        assert '@pcc_gc_store_root(' not in block
    assert checks > 0
