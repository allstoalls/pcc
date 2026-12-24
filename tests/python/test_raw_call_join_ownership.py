"""Raw buffers retain their explicit ABI across conditional calls.

These checks emit and verify single-module IR only.
"""

import re

from pcc.frontends.python.pipeline import compile_python
from tests.owned_ir_validation import verify_ir_text


def _body(text, name):
    match = re.search(
        r"^define[^\n]*@" + re.escape(name) + r"\([^\n]*\).*?^}",
        text, re.M | re.S,
    )
    assert match, name
    return match.group(0)


def test_explicit_raw_call_join_keeps_managed_join_control(tmp_path):
    source = tmp_path / "join_control.py"
    source.write_text('''from pcc.extern import c_ptr
from pcc.unsafe import malloc, free
__pcc_runtime_port__ = True
def first() -> c_ptr:
    return malloc(8)
def second() -> c_ptr:
    return malloc(16)
def raw_join(flag: bool) -> c_ptr:
    result = first() if flag else second()
    return result
def raw_consumer(flag: bool) -> None:
    result = raw_join(flag)
    free(result)
def managed_join(first: str, second: str, flag: bool) -> str:
    return first if flag else second
''')
    output = source.with_suffix(".ll")
    compile_python(
        str(source), str(output), emit_llvm_only=True, python_library=True,
        backend="self", target_triple="arm64-apple-darwin",
    )
    text = output.read_text()
    verify_ir_text(text)
    for name in ("first", "second", "raw_join", "raw_consumer"):
        body = _body(text, "user_join_control_" + name)
        assert not re.search(r"\bcall[^\n]*@pcc_gc_(?!safepoint)", body), body
    assert "@free(" in _body(text, "user_join_control_raw_consumer")
    managed = _body(text, "user_join_control_managed_join")
    # Both operands are borrowed parameters: one retain owns the joined value
    # while they still hold it.
    joined = re.search(r"(%\S+) = phi ptr ", managed).group(1)
    retained = managed.index("@pcc_gc_retain(ptr " + joined + ")")
    assert retained < managed.index("@pcc_gc_frame_leave_local(")
