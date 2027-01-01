"""Module-qualified constructors keep Python operand shape until binding."""
import ast
import re

import pytest

from tests.owned_ir_validation import emits_declared_target_object
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.type_infer import infer_module

PROVIDER = '''class Required:
    def __init__(self, a, /, b, *, c):
        self.a = a
        self.b = b
        self.c = c
class AllKinds:
    def __init__(self, a, /, b=2, *items, c=3, **extras):
        self.a = a
        self.b = b
        self.items = items
        self.c = c
        self.extras = extras
class Ordered:
    def __init__(self, first, second, third):
        self.first = first
'''


def _compile(tmp_path, monkeypatch, body, provider_source=PROVIDER):
    monkeypatch.setenv('PCC_PYTHON_IR_PASSES', 'off')
    monkeypatch.setenv('PCC_DIRECT_INDEXED_KERNEL_EMIT', '0')
    monkeypatch.setenv('PCC_DIRECT_INDEXED_KERNEL_CAPTURE', '0')
    provider = tmp_path / 'binding_provider.py'
    entry = tmp_path / 'entry.py'
    provider.write_text(provider_source)
    entry.write_text('import binding_provider as provider\n' + body)
    modules, exports, _ = build_closed_world_context(
        [str(provider), str(entry)], ['binding_provider', 'entry'])
    outputs = []
    for module in modules:
        typed = infer_module(module, external_exports={
            key: value for key, value in exports.items() if key != module.name})
        codegen = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode='on')
        codegen._prefer_native_callable_values = True
        codegen._native_module_exports = exports
        emitted = str(codegen.generate(typed))
        (tmp_path / (module.name + '.ll')).write_text(emitted)
        assert emits_declared_target_object(emitted)
        assert not re.search(r'\bcall [^\n]*@py_cpy_', emitted)
        outputs.append(emitted)
    return outputs[-1]


def _body(text, name='probe'):
    match = re.search(r'^define [^\n]*@user_entry_' + name + r'\([^\n]*\).*?^}', text, re.M | re.S)
    assert match is not None, name
    return match.group(0)


CALLS = [
    'provider.Required(1, 2, c=3)',
    'provider.Required(1, c=3, b=2)',
    'provider.AllKinds(1, 2, 4, 5, c=3, extra=6)',
    'provider.AllKinds(1, a=7)',  # positional-only name belongs in **extras
    'provider.AllKinds(1)',
    'provider.AllKinds(*(1, 2, 4), **{"c": 3, "extra": 6})',
    'provider.AllKinds(1, **{"c": 3}, extra=6, **{"last": 7})',
    'provider.Required(1, 2, b=3, c=4)',  # runtime duplicate binding
    'provider.Required(a=1, b=2, c=3)',  # runtime positional-only diagnostic
    'provider.Required(1, c=3)',  # runtime missing argument
    'provider.Required(1, 2, **{"c": 3}, **{"c": 4})',
    'provider.Required(1, 2, c=3, **{"c": 4})',
]
# Expand a real mapping on the same calls to exercise the unpacking call.
UNPACKED = [expr[:-1] + ', **{})' for expr in CALLS if '*' not in expr]


@pytest.mark.parametrize('expression', CALLS + UNPACKED)
def test_imported_constructor_uses_one_published_binder(tmp_path, monkeypatch, expression):
    text = _compile(tmp_path, monkeypatch, 'def probe():\n    return ' + expression + '\n')
    body = _body(text)
    call = ast.parse(expression, mode='eval').body
    if any(kw.arg is None for kw in call.keywords):
        binder = 'py_obj_call_unpacked_roots'
    elif call.keywords:
        binder = 'py_obj_call_keywords_borrowed_roots'
    else:
        binder = 'py_obj_call_value_roots'
    calls = list(re.finditer(r'\bcall [^\n]*@py_obj_call_(?:slots|\w+_roots)\(([^\n)]*)\)', body))
    assert len(calls) == 1 and '@' + binder + '(' in calls[0][0]
    assert not re.search(r'\bcall [^\n]*@py_obj_call\(', body)
    assert not re.search(r'\bcall [^\n]*@user_binding_provider_[^\n]*__init__\(', body)
    aliases = dict(re.findall(r'(%[^\s]+) = bitcast ptr (%[^\s]+) to ptr', body))

    def root_slot(value):
        seen = set()
        while value in aliases:
            assert value not in seen, value
            seen.add(value)
            value = aliases[value]
        return value

    slots = [root_slot(value) for value in re.findall(r'ptr (%[^,\s]+)', calls[0].group(1))]
    # The ABI points to an array of owning cells followed by keyword
    # names. Follow the actual stores, including each literal's cell.
    target, sources, result = slots
    # A mapping that is followed by more than constants is merged in place.
    merged = any(kw.arg is None and not all(isinstance(later.value, ast.Constant) for later in call.keywords[i + 1:])
                 for i, kw in enumerate(call.keywords))
    named = 1 if merged else len(call.keywords)
    count = len(call.args) + named
    packed = len(call.args) + 256 * named
    packed += sum(65536 << i for i, arg in enumerate(call.args) if isinstance(arg, ast.Starred))
    assert f', i64 {packed}, ptr ' in calls[0][0]
    addresses = re.findall(
        r'(%[\w.]+) = getelementptr \[\d+ x ptr\], ptr ' + re.escape(sources)
        + r', i32 0, i32 (\d+)', body[:calls[0].start()])
    assert [int(i) for _, i in addresses] == list(range(count + named))
    items = []
    for addr, _ in addresses[:count]:
        value, = re.findall(r'store ptr (%[\w.]+), ptr ' + re.escape(addr) + r'\s',
                            body[:calls[0].start()])
        items.append(root_slot(value))
    roles = ['item'] * count
    if merged:
        roles[-1] = 'kwargs'
    # What holds a constant needs no owner.
    constants = [slot for slot in items if '.item.constant.' in slot]
    assert all(re.search(re.escape(slot) + r' = alloca ptr\b', body) for slot in constants)
    owned = [(role, slot) for role, slot in zip(roles, items) if slot not in constants]
    roles = ['callable', *(role for role, _ in owned), 'result']
    slots = [target, *(slot for _, slot in owned), result]
    assert len(slots) == len(set(slots)) == len(roles)
    class_name = expression.split('provider.', 1)[1].split('(', 1)[0]
    registrations = list(re.finditer(
        r'\bcall [^\n]*@pcc_gc_frame_enter_lifo(?:_local)?(?:_mapped)?\(ptr [^,\n]+, ptr ([^\n)]+)\)', body))
    # Each distinct owning cell uses the lexical LIFO protocol, including
    # the result cell that survives operand cleanup until the final take.
    for role, slot in zip(roles, slots):
        assert slot.startswith('%compiled.module.call.' + class_name + '.' + role + '.operand.')
        allocation = re.search(re.escape(slot) + r' = alloca ptr\b', body)
        initialized = re.search(r'store ptr null, ptr ' + re.escape(slot) + r'(?=\s|$)', body)
        registered = [match for match in registrations if root_slot(match.group(1)) == slot]
        assert allocation is not None and initialized is not None
        assert len(registered) == 1
        assert allocation.start() < initialized.start() < registered[0].start() < calls[0].start()
    # Each binder returns status and retains the published result
    # through operand cleanup and transfers that same owner at the return.
    takes = list(re.finditer(r'\bcall [^\n]*@pcc_gc_take_slot\(ptr ([^,\n)]+)\)', body))
    assert len(takes) == 1
    assert root_slot(takes[0].group(1)) == slots[-1]
    assert calls[0].start() < takes[0].start()
    # Follow successful CFG edges, since error cleanup blocks can appear
    # between the invocation and take in textual order.
    from pcc.backend.self_backend_kernel import get_indexed_function_kernel
    from pcc.backend.self_backend_parse import parse_self_backend_module
    function = next(fn for fn in parse_self_backend_module(text).functions
                    if fn.name == 'user_entry_probe')
    blocks = get_indexed_function_kernel(function).materialize_legacy_blocks(function)
    by_name = {block.name: block for block in blocks}
    block = next(block for block in blocks if any(
        ins.kind == 'call' and ins.data[2] == binder for ins in block.instructions))
    left, cleared, seen = [], [], set()
    finished = False
    while not finished:
        assert block.name not in seen
        seen.add(block.name)
        for ins in block.instructions:
            if ins.kind != 'call':
                continue
            runtime = ins.data[2]
            if runtime == 'pcc_gc_take_slot':
                finished = True
                break
            leave = runtime.startswith('pcc_gc_frame_leave_lifo')
            if leave or runtime == 'pcc_gc_store_root':
                owner = root_slot('%' + ins.data[4][0][1])
                if owner in slots:
                    (left if leave else cleared).append(owner)
        if not finished:
            term = block.terminator
            assert term.kind in ('br', 'br_cond')
            block = by_name[term.data[0] if term.kind == 'br' else term.data[2]]
    assert left == [*reversed(slots[:-1]), slots[-1]]
    assert slots[-1] not in cleared, 'result owner must survive operand cleanup until take'



@pytest.mark.parametrize('expression,order', [
    ('provider.Ordered(first=step_first(), third=step_third(), second=step_second())',
     ['first', 'third', 'second']),
    ('provider.Ordered(step_first(), third=step_third(), second=step_second())',
     ['first', 'third', 'second']),
    ('provider.AllKinds(step_first(), **mapping_one(), extra=step_second(), **mapping_two())',
     ['first', 'mapping_one', 'second', 'mapping_two']),
])
def test_imported_constructor_evaluates_operands_once_in_source_order(tmp_path, monkeypatch, expression, order):
    source = '''def step_first():
    print("first")
    return 1
def step_second():
    print("second")
    return 2
def step_third():
    print("third")
    return 3
def mapping_one():
    print("mapping_one")
    return {"c": 3}
def mapping_two():
    print("mapping_two")
    return {"last": 4}
def probe():
    return ''' + expression + '\n'
    body = _body(_compile(tmp_path, monkeypatch, source))
    calls = re.findall(r'\bcall [^\n]*@user_entry_(step_first|step_second|step_third|mapping_one|mapping_two)\(', body)
    assert [call.removeprefix('step_') for call in calls] == order


def test_native_binding_fixture_verifies_owned_ir(tmp_path, monkeypatch):
    from pathlib import Path
    source = Path(__file__).with_name('test_imported_constructor_binding_native.py').read_text()
    constants = {node.targets[0].id: ast.literal_eval(node.value)
                 for node in ast.parse(source).body if isinstance(node, ast.Assign)
                 and isinstance(node.targets[0], ast.Name)
                 and node.targets[0].id in ('PROVIDER_SOURCE', 'ENTRY_SOURCE')}
    _compile(tmp_path, monkeypatch, constants['ENTRY_SOURCE'], constants['PROVIDER_SOURCE'])
