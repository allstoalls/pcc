"""Manual-runtime direct tuple producers transfer the hidden source owner."""
import re

from tests.python.test_manual_pointer_adapters import compile_ir, body


SOURCE = '''from pcc.unsafe import null, ptr_is_null
from pcc.extern import c_abi_export
__pcc_runtime_port__ = True

@c_abi_export("raw_unpack_marker")
def marker() -> int:
    return 1

def fresh(value):
    if ptr_is_null(value):
        return null(), null()
    return value, null()

def borrowed(value):
    return value

def mixed(value, flag: int):
    if flag:
        return value, null()
    return value

def falls_through(value, flag: int):
    if flag:
        return value, null()

def different_arity(value, flag: int):
    if flag:
        return value, null(), null()
    return value, null()

def consume_fresh(value) -> int:
    first, second = fresh(value)
    return ptr_is_null(first)

def consume_borrowed(value) -> int:
    first, second = borrowed(value)
    return ptr_is_null(first)

def consume_mixed(value, flag: int) -> int:
    first, second = mixed(value, flag)
    return ptr_is_null(first)

def consume_fallthrough(value, flag: int) -> int:
    first, second = falls_through(value, flag)
    return ptr_is_null(first)

def consume_different_arity(value, flag: int) -> int:
    first, second = different_arity(value, flag)
    return ptr_is_null(first)

def manual_binding(value):
    pair = fresh(value)
    return pair
'''


def _source_owner_calls(text, callee):
    match = re.search(r"(%[-.a-zA-Z0-9_]+) = call ptr[^\n]*@user_manual_adapter_probe_"+callee+r"\(", text)
    assert match, (callee,text)
    value=match.group(1)
    reads=re.findall(r"@py_(?:obj_getitem|tuple_get)\([^\n]*ptr "+re.escape(value)+r"(?:,|\))",text)
    releases=list(re.finditer(r"@(?:pcc_gc_release(?:_known)?|py_decref)\([^\n]*ptr "+re.escape(value)+r"\)",text))
    return match,reads,releases


def test_raw_runtime_single_use_proven_tuple_owner_is_released_after_unpack(tmp_path):
    ir=compile_ir(tmp_path,SOURCE,runtime_library=True)
    fresh=body(ir,"consume_fresh")
    match,reads,releases=_source_owner_calls(fresh,"fresh")
    assert len(reads)==2
    assert len(releases)==1
    assert releases[0].start()>fresh.rindex(reads[-1])


def test_raw_runtime_borrowed_ambiguous_and_named_manual_call_stay_unchanged(tmp_path):
    ir=compile_ir(tmp_path,SOURCE,runtime_library=True)
    for user,callee in (("consume_borrowed","borrowed"),("consume_mixed","mixed"),
                         ("consume_fallthrough","falls_through"),("consume_different_arity","different_arity")):
        match,reads,releases=_source_owner_calls(body(ir,user),callee)
        assert len(reads)==2 and not releases
    _,reads,releases=_source_owner_calls(body(ir,"manual_binding"),"fresh")
    assert not reads and not releases
