"""Exercise Linux x86-64 ELF TLS placement of aggregates of numbers and addresses."""

import pytest

from pcc.backend import BackendUnavailable
from pcc.backend.self_backend_x86_64_linux import emit_x86_64_linux_asm

HEADER = 'target triple = "x86_64-unknown-linux-gnu"\n'
MODULE = '''
@live = global [2 x i32] [i32 1, i32 2]
@cache = thread_local global [2 x ptr] %s, align 8
define ptr @get() {
entry:
  ret ptr @cache
}
'''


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


@pytest.mark.parametrize("literal,rows", (
    ("[ptr @live, ptr null]", ".quad live\n  .quad 0"),
    ("[ptr null, ptr getelementptr inbounds ([2 x i32], ptr @live, i64 0, i64 1)]", ".quad 0\n  .quad live+4"),
    ("[ptr bitcast (ptr @live to ptr), ptr @get]", ".quad live\n  .quad get"),
    ("[ptr inttoptr (i64 5 to ptr), ptr null]", ".quad 5\n  .quad 0"),
))
def test_addresses_of_ordinary_objects_are_part_of_the_thread_image(literal, rows):
    asm = emit_x86_64_linux_asm(HEADER + MODULE % literal)
    assert '.section .tdata,"awT",@progbits' in asm
    assert "cache:\n  " + rows + "\n" in asm


@pytest.mark.parametrize("literal", ("[ptr undef, ptr null]", "[ptr null]", "[i64 0, ptr null]"))
def test_tls_pointer_array_does_not_admit_unproved_literals(literal):
    with pytest.raises(BackendUnavailable, match="ELF TLS lowering supports numbers, addresses and records of these") as rejected:
        emit_x86_64_linux_asm(HEADER + MODULE % literal)
    assert "for 'cache'" in str(rejected.value)
    assert repr(literal) in str(rejected.value)


@pytest.mark.parametrize("kind", ("", "thread_local "))
def test_address_of_a_thread_local_object_is_no_initializer(kind):
    # Every thread has its own object, so the linker has no address for it.
    with pytest.raises(BackendUnavailable, match="cannot store a TLS address in a global initializer"):
        emit_x86_64_linux_asm(HEADER + '''
@own = thread_local global i32 1
@pointer = ''' + kind + '''global ptr @own, align 8
define ptr @get() {
entry:
  ret ptr @pointer
}
''')
