"""Exercise Linux x86-64 ELF TLS placement of relocation-free aggregates."""

import pytest

from pcc.backend import BackendUnavailable
from pcc.backend.self_backend_x86_64_linux import emit_x86_64_linux_asm

HEADER = 'target triple = "x86_64-unknown-linux-gnu"\n'


def test_zero_nested_record_and_explicit_null_array_use_tbss():
    asm = emit_x86_64_linux_asm(HEADER + '''
%Big = type { i32, [1023 x i32] }
%Scratch = type { [7 x %Big], [16384 x i8] }
@scratch = thread_local global %Scratch zeroinitializer, align 4
@cache = thread_local global [5 x ptr] [ptr null, ptr null, ptr null, ptr null, ptr null], align 8

define ptr @get_scratch() {
entry:
  ret ptr @scratch
}
define ptr @get_cache() {
entry:
  ret ptr @cache
}
''')
    assert '.section .tbss,"awT",@nobits' in asm
    assert '.section .tdata,"awT",@progbits' not in asm
    assert 'scratch:\n  .zero 45056' in asm
    assert 'cache:\n  .zero 40' in asm


@pytest.mark.parametrize("literal", (
    "[ptr @live, ptr null]", "[ptr undef, ptr null]",
    "[ptr null]", "[i64 0, ptr null]",
))
def test_tls_pointer_array_does_not_admit_addresses_or_unproved_literals(literal):
    with pytest.raises(BackendUnavailable, match="ELF TLS lowering supports numbers, null pointers and records of these") as rejected:
        emit_x86_64_linux_asm(HEADER + '''
@live = global i32 1
@cache = thread_local global [2 x ptr] ''' + literal + ''', align 8
define ptr @get() {
entry:
  ret ptr @cache
}
''')
    assert "for 'cache'" in str(rejected.value)
    assert repr(literal) in str(rejected.value)
