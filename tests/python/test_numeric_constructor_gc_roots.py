"""Checked numeric constructor transport with collections at real callback boundaries."""
from contextlib import nullcontext
import pytest
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_parse import parse_self_backend_module
from tests.python.indexed_receipt_support import decoded_module
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime, select_program_ir

PROGRAM = '''
import gc

gc.disable()
events = []

class Marker:
    def __init__(self, label):
        self.label = label
        self.cycle = [self]
    def __del__(self):
        events.append(self.label)

def force(label):
    before = events.count(label)
    m = Marker(label)
    del m
    gc.collect()
    assert events.count(label) == before + 1

class Payload:
    def __init__(self, value):
        self.value = value
    def __int__(self):
        force("int conversion")
        return self.value
    def __float__(self):
        force("float conversion")
        return float(self.value)

class Count(int):
    def __new__(cls, value):
        force("new int")
        item = super().__new__(cls, value)
        item.anchor = value
        force("returned int")
        assert item.anchor is value
        return item
    def __init__(self, value):
        force("init int")
        assert self.anchor is value
        assert int(self) == value.value

class Weight(float):
    def __new__(cls, value):
        force("new float")
        item = super().__new__(cls, value)
        item.anchor = value
        force("returned float")
        assert item.anchor is value
        return item
    def __init__(self, value):
        force("init float")
        assert self.anchor is value
        assert float(self) == value.value

class Fail(int):
    def __new__(cls, value):
        force("new fail")
        item = super().__new__(cls, value)
        item.anchor = Marker("failed result")
        return item
    def __init__(self, value):
        force("init fail")
        raise ValueError("expected")

def make_count(value):
    return Count(value)

def make_weight(value):
    return Weight(value)

def make_fail(value):
    return Fail(value)

def construct(value):
    count = make_count(Payload(value))
    weight = make_weight(Payload(value + 1))
    print("NUMERIC_GC_ROOT", int(count), float(weight), count.anchor.value, weight.anchor.value)
    try:
        make_fail(Payload(value))
    except ValueError as e:
        print(str(e))
    gc.collect()
    print("failure owner released", "failed result" in events)
    print("callbacks", events.count("new int"), events.count("init int"), events.count("new float"), events.count("init float"), events.count("new fail"), events.count("init fail"))

construct(123)
'''
EXPECTED = "NUMERIC_GC_ROOT 123 124.0 123 124\nexpected\nfailure owner released True\ncallbacks 1 1 1 1 1 1\n"


def check_ir(modules):
    selected=select_program_ir(modules,'NUMERIC_GC_ROOT')
    raw=modules[selected[0]]
    context=decoded_module(raw) if isinstance(raw,bytes) else nullcontext(parse_self_backend_module(raw))
    with context as module:
        functions={fn.name:fn for fn in module.functions}
        def callees(name):
            kernel=get_indexed_function_kernel(functions['user_program_'+name])
            return [op.data[2] for i in range(len(kernel.block_names))
                    for op in kernel.diagnostic_block(i).instructions if op.kind=='call']
        # Observe the actual executable's vector route rather than accepting
        # only equal output that could be produced by the generic call path.
        for name in ('make_count','make_weight','make_fail'):
            calls=callees(name)
            assert calls.count('py_obj_call_vector_borrowed_roots')==1
            assert 'py_obj_call_slots' not in calls
            assert 'py_tuple_from_owned_roots' not in calls
        for name in ('Count___new__','Weight___new__','Fail___new__'):
            calls=callees(name)
            assert 'py_super_new_lookup_slots' in calls
            assert 'py_obj_call_vector_borrowed_roots' in calls
    return selected


@pytest.mark.integration
def test_numeric_constructor_roots_are_live_during_collection(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    assert_owned_program(PROGRAM,EXPECTED,tmp_path,python_program_compiler,
                         request.node.callspec.params['python_program_compiler'],
                         explicit_owned_runtime,capfd,emitted_ir_check=check_ir,
                         retain_dump_evidence=True)
