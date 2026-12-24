"""A Python module's IR declares its own named types and no others."""

import pytest

TARGET = "x86_64-unknown-linux-gnu"
PAIR = '''from pcc.extern import c_abi_typed_export
from pcc.unsafe import f80_pair_first

__pcc_freestanding__ = True


@c_abi_typed_export("probe_first", "f80", ("complex_x87",))
def probe_first(value: complex) -> float:
    return f80_pair_first(value)
'''
PLAIN = '''from pcc import i64
from pcc.extern import c_abi_export

__pcc_freestanding__ = True


@c_abi_export("probe_next")
def probe_next(value: i64) -> i64:
    return value + 1
'''


@pytest.mark.usefixtures("host_compiler")
def test_a_named_type_stays_in_its_module(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    def ir_text(name, text):
        source = tmp_path / (name + ".py")
        source.write_text(text, encoding="utf-8")
        output = tmp_path / (name + ".ll")
        compile_python(str(source), str(output), emit_llvm_only=True, python_library=True,
                       backend="self", target_triple=TARGET)
        return output.read_text(encoding="utf-8")

    alone = ir_text("plain", PLAIN)
    assert "%pcc.c.sysv.complex_x87 = type { x86_fp80, x86_fp80 }" in ir_text("pair", PAIR)
    # The same process compiles many runtime modules one after another.
    assert ir_text("plain", PLAIN) == alone
