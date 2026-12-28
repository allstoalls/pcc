"""Typed x64 MIR admission and machine-register interference."""
from dataclasses import replace

import pytest

from pcc.backend import self_backend_x86_64_linux as x64
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.self_backend_prepare import prepare_parsed_module_for_target
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_precise_stackmaps import (
    PlannedManagedReload, PlannedRootLocation, PlannedSafepoint,
    build_function_stack_map_plan,
)

TRIPLE = 'target triple = "x86_64-unknown-linux-gnu"\n'
CALL_LOOP = TRIPLE + """declare i64 @callee(i64)
define i64 @work(i64 %a, i64 %n) {
entry:
  %x = add i64 %a, 3
  %r = call i64 @callee(i64 %x)
  %y = xor i64 %r, %x
  br label %loop
loop:
  %v = phi i64 [ %y, %entry ], [ %w, %body ]
  %i = phi i64 [ 0, %entry ], [ %j, %body ]
  %done = icmp eq i64 %i, %n
  br i1 %done, label %exit, label %body
body:
  %w = add i64 %v, %x
  %j = add i64 %i, 1
  br label %loop
exit:
  ret i64 %v
}
"""


def _prepare(text):
    module = prepare_parsed_module_for_target(
        parse_self_backend_module(text),
        aggregate_returned_indirect=x64._aggregate_returned_indirect,
    )
    func = module.functions[0]
    func.platform_frame_extra = 16 + x64.CALLEE_SAVED_AREA_SIZE
    plan = build_function_stack_map_plan(func, module.globals_, target="x86_64-linux")
    return func, plan


# The native tests link and execute a static Linux x86-64 program.
NATIVE_LINUX_X86_64 = pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))


def test_mir_call_constraints_and_phi_edges():
    from pcc.backend.self_backend_x86_mir import build_x86_mir, allocate_x86_mir, SYSV_ABI
    func, plan = _prepare(CALL_LOOP)
    kernel = get_indexed_function_kernel(func)
    mir = build_x86_mir(func, plan)
    assert mir is not None
    allocation = allocate_x86_mir(mir)
    x = kernel.value_id("x")
    n = kernel.value_id("n")
    r = kernel.value_id("r")
    assert allocation.registers[x] not in SYSV_ABI.caller_registers
    assert allocation.registers[n] not in SYSV_ABI.caller_registers
    assert allocation.registers[x] != allocation.registers[n]
    assert allocation.registers[r] in SYSV_ABI.caller_registers
    loop = kernel.block_id("loop")
    body = kernel.block_id("body")
    assert kernel.value_id("w") in mir.edge_uses[(body, loop)]
    assert kernel.value_id("j") in mir.edge_uses[(body, loop)]
    assert kernel.value_id("v") in mir.blocks[loop].phi_defs


def test_mir_pins_every_mapped_and_reload_home():
    from pcc.backend.self_backend_x86_mir import build_x86_mir, allocate_x86_mir
    text = TRIPLE + """define ptr @f(ptr %p, ptr %q) {
entry:
  %x = getelementptr i8, ptr %p, i64 8
  %y = load ptr, ptr %x
  %z = select i1 true, ptr %q, ptr %y
  ret ptr %z
}
"""
    func, plan = _prepare(text)
    kernel = get_indexed_function_kernel(func)
    x = kernel.value_id("x")
    y = kernel.value_id("y")
    z = kernel.value_id("z")
    # Exact root/reload cells may be mutated by their explicit protocol;
    # neither sources nor destinations can be silently register-only.
    record = PlannedSafepoint(0, ".Ltest", 0,
        (PlannedRootLocation(-kernel.value_slot_offset(x), True),),
        reloads=(PlannedManagedReload(-kernel.value_slot_offset(y), -kernel.value_slot_offset(z)),))
    root_plan = replace(plan, records=(record,))
    mir = build_x86_mir(func, root_plan)
    assert mir is not None
    assert {x, y, z} <= set(mir.pinned)
    allocation = allocate_x86_mir(mir)
    assert all(allocation.registers[value] == -1 for value in (x, y, z))


def test_mir_unsupported_function_falls_back_whole():
    from pcc.backend.self_backend_x86_mir import build_x86_mir
    text = TRIPLE + """define i64 @f(i64 %a, ...) {
entry:
  ret i64 %a
}
"""
    func, plan = _prepare(text)
    assert build_x86_mir(func, plan) is None


def test_mir_fixed_shift_and_division_clobbers():
    from pcc.backend.self_backend_x86_mir import build_x86_mir, allocate_x86_mir
    text = TRIPLE + """define i64 @f(i64 %a, i64 %b, i64 %c) {
entry:
  %shift = shl i64 %a, %b
  %q = udiv i64 %shift, %b
  %r = add i64 %q, %c
  ret i64 %r
}
"""
    func, plan = _prepare(text)
    kernel = get_indexed_function_kernel(func)
    mir = build_x86_mir(func, plan)
    assert mir is not None
    allocation = allocate_x86_mir(mir)
    # c is live through CL and RAX/RDX fixed-register operations.
    assert allocation.registers[kernel.value_id("c")] not in (0, 1, 2)


@NATIVE_LINUX_X86_64
def test_mir_owned_native_call_phi_and_flag_branch(monkeypatch, tmp_path):
    import platform
    import subprocess
    import sys
    import pytest
    from pcc.backend.elf_x86_64 import link_static_executable
    from pcc.backend.x86_64_asm_driver import assemble_file
    start=""" .intel_syntax noprefix
.text
.globl _start
_start:
  mov r12, 101
  mov r13, 102
  mov r14, 103
  mov r15, 104
  mov rbx, 105
  mov rdi, 9
  mov rsi, 3
  call work
  cmp rax, 36
  jne .Lbad
  cmp r12, 101
  jne .Lbad
  cmp r13, 102
  jne .Lbad
  cmp r14, 103
  jne .Lbad
  cmp r15, 104
  jne .Lbad
  cmp rbx, 105
  jne .Lbad
  xor edi, edi
  jmp .Lexit
.Lbad:
  mov edi, 1
.Lexit:
  mov eax, 60
  syscall
.globl callee
callee:
  mov rax, rdi
  mov rcx, 7
  mov rdx, 8
  mov r8, 9
  mov r9, 10
  ret
"""
    outputs=[]
    for flag,compact in (("0","0"),("1","0"),("1","1")):
        monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR",flag)
        monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR_COMPACT",compact)
        assembly=x64.emit_x86_64_linux_asm(CALL_LOOP)
        outputs.append(assembly)
        exe=tmp_path/("mir-"+flag+compact)
        exe.write_bytes(link_static_executable([assemble_file(start),assemble_file(assembly)]))
        exe.chmod(0o755)
        result=subprocess.run([str(exe)],capture_output=True,timeout=10)
        assert (result.returncode,result.stdout,result.stderr)==(0,b"",b"")
    assert outputs[0]!=outputs[1]
    assert outputs[1]!=outputs[2]
    assert "  sete " not in outputs[1]


def test_mir_unsupported_fallback_default_exact(monkeypatch):
    text=TRIPLE+"""define i64 @f(i64 %a, ...) {
entry:
  ret i64 %a
}
"""
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR","0")
    baseline=x64.emit_x86_64_linux_asm(text)
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR","1")
    assert x64.emit_x86_64_linux_asm(text)==baseline


@NATIVE_LINUX_X86_64
def test_mir_owned_native_parallel_swap_stack_args_and_fixed_regs(monkeypatch,tmp_path):
    import platform
    import subprocess
    import sys
    import pytest
    from pcc.backend.elf_x86_64 import link_static_executable
    from pcc.backend.x86_64_asm_driver import assemble_file
    source=TRIPLE+"""declare i64 @sum8(i64,i64,i64,i64,i64,i64,i64,i64)
define i64 @swap(i64 %n) {
entry:
  br label %loop
loop:
  %a = phi i64 [ 1, %entry ], [ %b, %body ]
  %b = phi i64 [ 2, %entry ], [ %a, %body ]
  %i = phi i64 [ 0, %entry ], [ %j, %body ]
  %done = icmp eq i64 %i, %n
  br i1 %done, label %exit, label %body
body:
  %j = add i64 %i, 1
  br label %loop
exit:
  %x = sub i64 %a, %b
  ret i64 %x
}
define i64 @fixed(i64 %a,i64 %b,i64 %c) {
entry:
  %x = shl i64 %a,%b
  %q = udiv i64 %x,%b
  %r = add i64 %q,%c
  ret i64 %r
}
define i64 @stackargs(i64 %a,i64 %b,i64 %c,i64 %d,i64 %e,i64 %f,i64 %g,i64 %h) {
entry:
  %x = call i64 @sum8(i64 %h,i64 %g,i64 %f,i64 %e,i64 %d,i64 %c,i64 %b,i64 %a)
  %r = sub i64 %x,%a
  ret i64 %r
}
"""
    start=""" .intel_syntax noprefix
.text
.globl _start
_start:
  mov rdi,3
  call swap
  cmp rax,1
  jne .Lbad
  mov rdi,4
  call swap
  cmp rax,-1
  jne .Lbad
  mov rdi,10
  mov rsi,3
  mov rdx,7
  call fixed
  cmp rax,33
  jne .Lbad
  mov rdi,1
  mov rsi,2
  mov rdx,3
  mov rcx,4
  mov r8,5
  mov r9,6
  sub rsp,16
  mov QWORD PTR [rsp],7
  mov QWORD PTR [rsp + 8],8
  call stackargs
  add rsp,16
  cmp rax,35
  jne .Lbad
  xor edi,edi
  jmp .Lexit
.Lbad:
  mov edi,1
.Lexit:
  mov eax,60
  syscall
.globl sum8
sum8:
  mov rax,rdi
  add rax,rsi
  add rax,rdx
  add rax,rcx
  add rax,r8
  add rax,r9
  mov r10,QWORD PTR [rsp + 8]
  add rax,r10
  mov r10,QWORD PTR [rsp + 16]
  add rax,r10
  ret
"""
    assemblies=[]
    for flag,compact in (("0","0"),("1","0"),("1","1")):
        monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR",flag)
        monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR_COMPACT",compact)
        assembly=x64.emit_x86_64_linux_asm(source);assemblies.append(assembly)
        exe=tmp_path/("mir-fixed-"+flag+compact)
        exe.write_bytes(link_static_executable([assemble_file(start),assemble_file(assembly)]))
        exe.chmod(0o755)
        result=subprocess.run([str(exe)],capture_output=True,timeout=10)
        assert (result.returncode,result.stdout,result.stderr)==(0,b"",b"")
    assert assemblies[0]!=assemblies[1]


def test_mir_cas_pair_admission_and_escape_fallback():
    from pcc.backend.self_backend_x86_mir import build_x86_mir, allocate_x86_mir
    text=TRIPLE+"""define i64 @cas(ptr %p,i64 %old,i64 %new) {
entry:
  %pair = cmpxchg ptr %p, i64 %old, i64 %new acq_rel acquire
  %value = extractvalue { i64, i1 } %pair, 0
  %success = extractvalue { i64, i1 } %pair, 1
  %flag = zext i1 %success to i64
  %result = add i64 %value, %flag
  ret i64 %result
}
"""
    func,plan=_prepare(text)
    mir=build_x86_mir(func,plan)
    assert mir is not None
    kernel=get_indexed_function_kernel(func)
    pair=kernel.value_id("pair")
    assert pair in mir.pinned
    assert set(mir.pair_extracts.values())=={(pair,0,"e"),(pair,1,"e")}
    allocation=allocate_x86_mir(mir)
    assert allocation.registers[pair]==-1
    # A pair moved through a phi cannot use the ephemeral RAX/FLAGS result.
    escape=TRIPLE+"""define i64 @escape(ptr %p,i64 %old,i64 %new) {
entry:
  %pair = cmpxchg ptr %p, i64 %old, i64 %new acq_rel acquire
  br label %next
next:
  %value = extractvalue { i64, i1 } %pair, 0
  ret i64 %value
}
"""
    f,p=_prepare(escape)
    assert build_x86_mir(f,p) is None


@NATIVE_LINUX_X86_64
def test_mir_owned_native_cas_old_success_and_memset(monkeypatch,tmp_path):
    import platform,subprocess,sys
    import pytest
    from pcc.backend.elf_x86_64 import link_static_executable
    from pcc.backend.x86_64_asm_driver import assemble_file
    source=TRIPLE+"""declare void @llvm.memset.p0.i64(ptr,i8,i64,i1)
define i64 @cas(ptr %p,i64 %old,i64 %new) {
entry:
  %pair = cmpxchg ptr %p, i64 %old, i64 %new acq_rel acquire
  %value = extractvalue { i64, i1 } %pair, 0
  %success = extractvalue { i64, i1 } %pair, 1
  %flag = zext i1 %success to i64
  %result = add i64 %value, %flag
  ret i64 %result
}
define void @fill(ptr %p,i64 %n,i8 %v) {
entry:
  call void @llvm.memset.p0.i64(ptr %p,i8 %v,i64 %n,i1 0)
  ret void
}
define void @clear(ptr %p) {
entry:
  call void @llvm.memset.p0.i64(ptr %p,i8 0,i64 16,i1 0)
  ret void
}
"""
    start=""" .intel_syntax noprefix
.text
.globl _start
_start:
  lea rdi,cell[rip]
  mov rsi,10
  mov rdx,20
  call cas
  cmp rax,11
  jne .Lbad
  lea rdi,cell[rip]
  mov rsi,10
  mov rdx,30
  call cas
  cmp rax,20
  jne .Lbad
  mov rax,QWORD PTR cell[rip]
  cmp rax,20
  jne .Lbad
  lea rdi,buffer[rip]
  mov rsi,5
  mov edx,7
  call fill
  lea r11,buffer[rip]
  movzx eax,BYTE PTR [r11 + 4]
  cmp eax,7
  jne .Lbad
  movzx eax,BYTE PTR [r11 + 5]
  cmp eax,9
  jne .Lbad
  lea rdi,buffer[rip]
  call clear
  lea r11,buffer[rip]
  mov rax,QWORD PTR [r11]
  or rax,QWORD PTR [r11 + 8]
  cmp rax,0
  jne .Lbad
  xor edi,edi
  jmp .Lexit
.Lbad:
  mov edi,1
.Lexit:
  mov eax,60
  syscall
.data
.p2align 3
cell:
  .quad 10
buffer:
  .byte 9,9,9,9,9,9,9,9,9,9,9,9,9,9,9,9
"""
    outputs=[]
    for flag,compact in (("0","0"),("1","0"),("1","1")):
        monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR",flag)
        monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR_COMPACT",compact)
        assembly=x64.emit_x86_64_linux_asm(source);outputs.append(assembly)
        exe=tmp_path/("mir-cas-"+flag+compact)
        exe.write_bytes(link_static_executable([assemble_file(start),assemble_file(assembly)]))
        exe.chmod(0o755)
        result=subprocess.run([str(exe)],capture_output=True,timeout=10)
        assert (result.returncode,result.stdout,result.stderr)==(0,b"",b"")
    assert outputs[0]!=outputs[1]


CONSTANT_FILLS = [*range(68), 255, 256, 257, 300, 1000, 65537, 70000]
FILLS_WITH_COUNT = [*range(100), 4101]


@NATIVE_LINUX_X86_64
@pytest.mark.parametrize("byte", [0, 7])
def test_mir_owned_native_memset_fills_the_bytes_and_nothing_else(monkeypatch, tmp_path, byte):
    import subprocess

    from pcc.backend.elf_x86_64 import link_static_executable
    from pcc.backend.x86_64_asm_driver import assemble_file

    # Each fill starts 16 + size % 5 bytes into the buffer, which holds 170 all over.
    declare = "declare void @llvm.memset.p0.i64(ptr,i8,i64,i1)\n"
    functions = [f"""define void @constant_{size}(ptr %p) {{
entry:
  call void @llvm.memset.p0.i64(ptr %p,i8 {byte},i64 {size},i1 0)
  ret void
}}
""" for size in CONSTANT_FILLS] + [f"""define void @counted(ptr %p,i64 %n) {{
entry:
  call void @llvm.memset.p0.i64(ptr %p,i8 {byte},i64 %n,i1 0)
  ret void
}}
"""]
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "1")
    assembly = x64.emit_x86_64_linux_asm(TRIPLE + declare + "".join(functions))
    # A big fill is a loop, not one store after another.
    assert assembly.count("\n") < 60 * len(functions)
    start, expected = [], b""
    for name, size in [(f"constant_{size}", size) for size in CONSTANT_FILLS] + [
            ("counted", size) for size in FILLS_WITH_COUNT]:
        before = 16 + size % 5
        length = before + size + 16
        start.append(f"""  lea rdi,buffer[rip]
  mov ecx,{length}
  call mark
  lea rdi,buffer[rip + {before}]
  mov rsi,{size}
  call {name}
  mov eax,1
  mov edi,1
  lea rsi,buffer[rip]
  mov rdx,{length}
  syscall
""")
        expected += b"\xaa" * before + bytes([byte]) * size + b"\xaa" * 16
    program = """ .intel_syntax noprefix
.text
mark:
  mov BYTE PTR [rdi + rcx - 1],170
  sub rcx,1
  jne mark
  ret
.globl _start
_start:
""" + "".join(start) + """  xor edi,edi
  mov eax,60
  syscall
.data
.p2align 4
buffer:
  .zero 70064
"""
    exe = tmp_path / "fill"
    exe.write_bytes(link_static_executable([assemble_file(program), assemble_file(assembly)]))
    exe.chmod(0o755)
    assert subprocess.run([str(exe)], capture_output=True, check=True, timeout=60).stdout == expected


def _overflow_program(cases):
    """A main that calls one function per operation and counts wrong pairs."""
    functions, checks = [], []
    names = sorted({(op, bits) for op, bits, *_ in cases})
    for op, bits in names:
        functions.append(f"""define i64 @{op}{bits}(i{bits} %a, i{bits} %b, i{bits} %want) {{
entry:
  %pair = call {{ i{bits}, i1 }} @llvm.{op}.with.overflow.i{bits}(i{bits} %a, i{bits} %b)
  %value = extractvalue {{ i{bits}, i1 }} %pair, 0
  %over = extractvalue {{ i{bits}, i1 }} %pair, 1
  %wrong = icmp ne i{bits} %value, %want
  %high = zext i1 %wrong to i64
  %low = zext i1 %over to i64
  %shifted = shl i64 %high, 1
  %both = or i64 %shifted, %low
  ret i64 %both
}}
""")
    for index, (op, bits, a, b, value, over) in enumerate(cases):
        checks.append(f"""  %r{index} = call i64 @{op}{bits}(i{bits} {a}, i{bits} {b}, i{bits} {value})
  %x{index} = xor i64 %r{index}, {over}
  %s{index} = or i64 %s{index - 1}, %x{index}
""" if index else f"""  %r0 = call i64 @{op}{bits}(i{bits} {a}, i{bits} {b}, i{bits} {value})
  %s0 = xor i64 %r0, {over}
""")
    declared = "".join(f"declare {{ i{bits}, i1 }} @llvm.{op}.with.overflow.i{bits}(i{bits}, i{bits})\n" for op, bits in names)
    return (TRIPLE + declared + "".join(functions) + "define i32 @main() {\nentry:\n" + "".join(checks)
            + f"  %status = trunc i64 %s{len(cases) - 1} to i32\n  ret i32 %status\n}}\n")


@NATIVE_LINUX_X86_64
@pytest.mark.parametrize("typed", ("1", "0"))
def test_mir_owned_native_signed_operations_with_overflow(monkeypatch, tmp_path, typed):
    from tests.c.test_self_backend_x86_64_aggregate_stores import _run_owned_program

    cases = []
    for bits in (32, 64):
        low, high = -(1 << (bits - 1)), (1 << (bits - 1)) - 1
        for op, exact in (("sadd", int.__add__), ("ssub", int.__sub__), ("smul", int.__mul__)):
            for a in (low, -7, 3, high):
                for b in (low, -1, 0, 9, high):
                    full = exact(a, b)
                    value = (full - low) % (1 << bits) + low
                    cases.append((op, bits, a, b, value, int(value != full)))
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", typed)
    program = _overflow_program(cases)
    assembly = x64.emit_x86_64_linux_asm(program)
    # The typed route reads the value and the flag where the operation left them.
    assert ("[rbp" not in assembly.split("smul64:\n", 1)[1].split(".size smul64", 1)[0]) is (typed == "1")
    _run_owned_program(program, tmp_path)


def test_mir_compact_preserves_pinned_cells_and_restores_input():
    from pcc.backend.self_backend_x86_mir import build_x86_mir,allocate_x86_mir
    from pcc.backend.self_backend_x86_mir_frame import compact_x86_mir_frame
    text=TRIPLE+"""define ptr @f(ptr %p,i64 %a) {
entry:
  %x = add i64 %a, 4
  %y = xor i64 %x, %a
  %q = getelementptr i8, ptr %p, i64 %y
  %r = load ptr, ptr %q
  ret ptr %r
}
"""
    func,plan=_prepare(text)
    kernel=get_indexed_function_kernel(func)
    q=kernel.value_id("q");r=kernel.value_id("r")
    q_offset=kernel.value_slot_offset(q);r_offset=kernel.value_slot_offset(r)
    record=PlannedSafepoint(0,".Lroot",0,
        (PlannedRootLocation(-q_offset,True),),
        reloads=(PlannedManagedReload(-q_offset,-r_offset),))
    rooted=replace(plan,records=(record,))
    mir=build_x86_mir(func,rooted)
    assert mir is not None
    allocation=allocate_x86_mir(mir)
    assert allocation.registers[q]==allocation.registers[r]==-1
    old_size=func.frame_size
    old_slots={name:slot.offset for name,slot in func.value_slots.items()}
    layout=compact_x86_mir_frame(func,rooted,mir,allocation)
    try:
        assert func.frame_size<old_size
        assert kernel.value_slot_offset(q)==layout.remap(q_offset)
        assert kernel.value_slot_offset(r)==layout.remap(r_offset)
        assert 8<=kernel.value_slot_offset(q)<=func.frame_size
        assert 8<=kernel.value_slot_offset(r)<=func.frame_size
    finally:
        layout.restore(func)
    assert func.frame_size==old_size
    assert {name:slot.offset for name,slot in func.value_slots.items()}==old_slots


@NATIVE_LINUX_X86_64
def test_mir_compact_native_root_reload_callback_exception(monkeypatch,tmp_path,precise_stackmap_tables):
    import platform,subprocess,sys
    import pytest
    from pcc.backend.elf_x86_64 import link_static_executable,parse_relocatable
    from pcc.backend.x86_64_asm_driver import assemble_file
    from pcc.backend.target_objects import emit_indexed_assembly,encode_assembly_object
    from tests.python.test_x86_64_managed_phi_liveness import ROOTED_LOOP
    start=""" .intel_syntax noprefix
.text
.globl _start
_start:
  lea rdi,original[rip]
  mov esi,1
  xor edx,edx
  xor ecx,ecx
  call rooted_phi
  cmp rax,1
  jne .Lbad
  lea rdi,original[rip]
  xor esi,esi
  xor edx,edx
  xor ecx,ecx
  call rooted_phi
  cmp rax,2
  jne .Lbad
  mov QWORD PTR error_mode[rip],1
  lea rdi,original[rip]
  mov esi,1
  xor edx,edx
  xor ecx,ecx
  call rooted_phi
  cmp rax,-1
  jne .Lbad
  mov rax,QWORD PTR bad[rip]
  or rax,QWORD PTR current_root[rip]
  cmp rax,0
  jne .Lbad
  xor edi,edi
  jmp .Lexit
.Lbad:
  mov edi,1
.Lexit:
  mov eax,60
  syscall
.globl pcc_gc_frame_enter
pcc_gc_frame_enter:
  mov QWORD PTR current_root[rip],rsi
  ret
.globl pcc_thread_safepoint
pcc_thread_safepoint:
  mov r10,QWORD PTR current_root[rip]
  lea r11,target[rip]
  mov QWORD PTR [r10],r11
  mov rax,42
  mov rcx,43
  mov rdx,44
  mov rsi,45
  mov rdi,46
  mov r8,47
  mov r9,48
  ret
.globl py_err_occurred
py_err_occurred:
  mov rax,QWORD PTR error_mode[rip]
  ret
.globl opaque_call
opaque_call:
  lea r10,target[rip]
  add r10,24
  cmp rdi,r10
  je .Lopaque_good
  mov QWORD PTR bad[rip],1
.Lopaque_good:
  ret
.globl pcc_gc_frame_leave
pcc_gc_frame_leave:
  cmp rdi,QWORD PTR current_root[rip]
  je .Lleave_good
  mov QWORD PTR bad[rip],1
.Lleave_good:
  mov QWORD PTR current_root[rip],0
  ret
.data
.p2align 3
current_root:
  .quad 0
error_mode:
  .quad 0
bad:
  .quad 0
original:
  .zero 64
target:
  .zero 64
"""
    sizes=[];assemblies=[];record_counts=[]
    for flag,compact in (("0","0"),("1","0"),("1","1")):
        monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR",flag)
        monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR_COMPACT",compact)
        plans=[]
        assembly=emit_indexed_assembly(parse_self_backend_module(ROOTED_LOOP),stack_map_plans_out=plans)
        assemblies.append(assembly)
        assert len(plans)==1
        sizes.append(plans[0].frame_size)
        records=plans[0].diagnostic_records()
        record_counts.append((len(records),sum(len(record.reloads) for record in records)))
        assert record_counts[-1][1]>0
        for record in records:
            for reload in record.reloads:
                assert -sizes[-1]<=reload.source_offset<0
                assert -sizes[-1]<=reload.destination_offset<0
        obj=encode_assembly_object(assembly,"x86_64-unknown-linux-gnu",stack_map_plans=plans)
        exe=tmp_path/("mir-root-"+flag+compact)
        exe.write_bytes(link_static_executable([assemble_file(start),parse_relocatable(obj)]))
        exe.chmod(0o755)
        result=subprocess.run([str(exe)],capture_output=True,timeout=10)
        assert (result.returncode,result.stdout,result.stderr)==(0,b"",b"")
    assert record_counts[0]==record_counts[1]==record_counts[2]
    assert assemblies[0]!=assemblies[1]!=assemblies[2]
    assert sizes[2]<sizes[1]==sizes[0]


def test_mir_pure_frame_plan_matches_mutating_stackmap_rebuild():
    from pcc.backend.self_backend_x86_mir import build_x86_mir,allocate_x86_mir
    from pcc.backend.self_backend_x86_mir_frame import (
        plan_x86_mir_frame,compact_x86_mir_frame,remap_plain_stack_map,
        stack_map_remap_is_exact,
    )
    from tests.python.test_x86_64_managed_phi_liveness import ROOTED_LOOP
    module=prepare_parsed_module_for_target(
        parse_self_backend_module(ROOTED_LOOP),
        aggregate_returned_indirect=x64._aggregate_returned_indirect,
    )
    func=module.functions[0];func.platform_frame_extra=16+x64.CALLEE_SAVED_AREA_SIZE
    old=build_function_stack_map_plan(func,module.globals_,target="x86_64-linux",identity_name=x64._asm_symbol(func.name))
    mir=build_x86_mir(func,old);assert mir is not None
    allocation=allocate_x86_mir(mir)
    original_size=func.frame_size
    original_slots={name:slot.offset for name,slot in func.value_slots.items()}
    layout=plan_x86_mir_frame(func,old,mir,allocation)
    direct=remap_plain_stack_map(old,layout)
    assert direct is not None and layout.new_size<original_size
    assert func.frame_size==original_size
    assert {name:slot.offset for name,slot in func.value_slots.items()}==original_slots
    oracle=compact_x86_mir_frame(func,old,mir,allocation)
    try:
        rebuilt=build_function_stack_map_plan(func,module.globals_,target="x86_64-linux",identity_name=x64._asm_symbol(func.name))
        assert direct==rebuilt
        assert stack_map_remap_is_exact(old,direct,oracle)
        assert sum(len(record.reloads) for record in direct.records)>0
    finally:
        oracle.restore(func)
    assert func.frame_size==original_size
    assert {name:slot.offset for name,slot in func.value_slots.items()}==original_slots


def test_mir_emits_raw_system_calls_and_windows_functions(monkeypatch):
    from pcc.backend.self_backend_x86_64_windows import emit_x86_64_windows_asm
    from tests.python.test_unsafe_syscall6 import _build_syscall6_module
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR","1")
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR_COMPACT","1")
    lines=x64.emit_x86_64_linux_asm(_build_syscall6_module()).splitlines()
    assert lines.count("  syscall")==1
    # Operands reach their registers directly: no value has a frame home.
    assert not any("[rbp -" in line for line in lines)
    windows=emit_x86_64_windows_asm(TRIPLE.replace("x86_64-unknown-linux-gnu","x86_64-pc-windows-msvc")+"""define i64 @f(i64 %a,i64 %b) {
entry:
  %r = add i64 %a,%b
  ret i64 %r
}
""")
    assert "  lea rax, [rcx + rdx]\n  ret\n" in "\n".join(
        line for line in windows.splitlines() if not line.startswith(".L"))


def test_mir_packed_adjacency_and_sparse_deaths_match_dense_oracle():
    from pcc.backend.self_backend_x86_mir import build_x86_mir, allocate_x86_mir
    from tests.python.test_x86_64_managed_phi_liveness import ROOTED_LOOP
    pointer_loop = TRIPLE + """declare ptr @next(ptr)
define ptr @pointers(ptr %p, ptr %q, i64 %n) {
entry:
  br label %loop
loop:
  %x = phi ptr [ %p, %entry ], [ %y, %body ]
  %i = phi i64 [ 0, %entry ], [ %j, %body ]
  %done = icmp eq i64 %i, %n
  br i1 %done, label %exit, label %body
body:
  %r = call ptr @next(ptr %x)
  %y = select i1 true, ptr %r, ptr %q
  %j = add i64 %i, 1
  br label %loop
exit:
  ret ptr %x
}
    """
    death_sites = 0
    no_death_sites = 0
    for text in (CALL_LOOP, ROOTED_LOOP, pointer_loop):
        func, plan = _prepare(text)
        mir = build_x86_mir(func, plan)
        assert mir is not None
        dense = allocate_x86_mir(mir)
        packed = allocate_x86_mir(mir, force_packed=True)
        assert packed.registers == dense.registers
        assert packed.interference == dense.interference
        assert packed.allowed == dense.allowed
        assert packed.saved == dense.saved
        assert packed.live_in == dense.live_in and packed.live_out == dense.live_out
        sparse = allocate_x86_mir(mir, keep_diagnostics=False, force_packed=True)
        assert sparse.registers == dense.registers and sparse.saved == dense.saved
        assert sparse.block_body_live == dense.block_body_live
        pinned = set(mir.pinned)
        for block in mir.blocks:
            for position, op in enumerate(block.instructions):
                live = dense.instruction_live_after[block.block_id][position]
                expected = any(v >= 0 and v not in pinned and mir.values[v].pointer
                               and not live & (1 << v) for v in op.inputs)
                actual = sparse.instruction_live_after[block.block_id][position]
                if expected:
                    assert actual == live
                    death_sites += 1
                else:
                    assert actual is None
                    no_death_sites += 1
    assert death_sites > 0 and no_death_sites > 0


def test_mir_packed_budget_falls_back_entire_function(monkeypatch):
    from pcc.backend import self_backend_x86_mir as planner
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "0")
    base = x64.emit_x86_64_linux_asm(CALL_LOOP)
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "1")
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR_COMPACT", "1")
    monkeypatch.setattr(planner, "_PACKED_GRAPH_MIN_VALUES", 0)
    monkeypatch.setattr(planner, "_PACKED_GRAPH_MAX_BYTES", 0)
    assert x64.emit_x86_64_linux_asm(CALL_LOOP) == base

def test_worker_object_cache_binds_both_choices_of_the_route(monkeypatch):
    import json
    from pcc.frontends.python.pipeline_self_backend_cache import _effective_backend_configuration
    typed, compact = "PCC_SELF_X86_TYPED_MIR", "PCC_SELF_X86_TYPED_MIR_COMPACT"
    monkeypatch.delenv(typed, raising=False)
    monkeypatch.delenv(compact, raising=False)

    def chosen():
        return tuple(value for name, value in json.loads(_effective_backend_configuration())
                     if name.startswith("x86-typed-mir"))

    default = _effective_backend_configuration()
    assert chosen() == (True, True)
    monkeypatch.setenv(typed, " yes ")
    monkeypatch.setenv(compact, "on")
    assert _effective_backend_configuration() == default
    monkeypatch.setenv(compact, "0")
    assert chosen() == (True, False)
    monkeypatch.setenv(typed, "off")
    assert chosen() == (False, False)
    monkeypatch.setenv(compact, "1")
    assert chosen() == (False, False)
    monkeypatch.delenv(typed)
    assert _effective_backend_configuration() == default
    # Call-frame information describes the prologue of the slot route.
    monkeypatch.setenv("PCC_SELF_X86_64_UNWIND_TABLES", "1")
    assert chosen() == (False, False)


def test_mir_plain_stackmap_remap_preserves_original_tuple_sharing():
    from pcc.backend.self_backend_x86_mir_frame import X86MIRFrame, remap_plain_stack_map
    _, plan = _prepare(CALL_LOOP)
    # One physical span moves by eight bytes; the later root does not move.
    layout = X86MIRFrame(64, [], [], [(0, 32, 8)], [], 48, True)
    shared_locations = (PlannedRootLocation(-24, True), PlannedRootLocation(-40, False))
    shared_reloads = (PlannedManagedReload(-24, -32, 8),)
    distinct_locations = tuple([PlannedRootLocation(-24, True), PlannedRootLocation(-40, False)])
    distinct_reloads = tuple([PlannedManagedReload(-24, -32, 8)])
    assert distinct_locations == shared_locations and distinct_locations is not shared_locations
    assert distinct_reloads == shared_reloads and distinct_reloads is not shared_reloads
    a = PlannedSafepoint(1, ".La", 0, shared_locations, 3, "", 11, shared_reloads)
    b = PlannedSafepoint(2, ".Lb", 1, shared_locations, 4, "err", 12, shared_reloads)
    c = PlannedSafepoint(3, ".Lc", 0, distinct_locations, 5, "", 13, distinct_reloads)
    d = PlannedSafepoint(4, ".Ld", 0, (shared_locations[1],), 6, "", 14, ())
    # Different source tuple identities can still share one exact element.
    e = PlannedSafepoint(5, ".Le", 0, tuple([shared_locations[0]]), 7, "", 15,
                         tuple([shared_reloads[0]]))
    original = replace(plan, frame_size=80, records=(a, b, c, d, e))
    remapped = remap_plain_stack_map(original, layout)
    assert remapped is not None and remapped.frame_size == 64
    aa, bb, cc, dd, ee = remapped.records
    expected_locations = (PlannedRootLocation(-16, True), PlannedRootLocation(-40, False))
    expected_reloads = (PlannedManagedReload(-16, -24, 8),)
    assert aa == replace(a, locations=expected_locations, reloads=expected_reloads)
    assert bb == replace(b, locations=expected_locations, reloads=expected_reloads)
    assert cc == replace(c, locations=expected_locations, reloads=expected_reloads)
    # Preserve only the input plan's exact immutable sharing, never merge
    # distinct-but-equal tuples or mutate their old offsets.
    assert aa.locations is bb.locations and aa.reloads is bb.reloads
    assert aa.locations is not cc.locations and aa.reloads is not cc.reloads
    assert aa.locations[0] is not cc.locations[0] and aa.reloads[0] is not cc.reloads[0]
    assert ee.locations is not aa.locations and ee.reloads is not aa.reloads
    assert ee.locations[0] is aa.locations[0] and ee.reloads[0] is aa.reloads[0]
    assert aa.locations[1] is shared_locations[1]
    assert dd is d
    assert original.records == (a, b, c, d, e)
    assert a.locations[0].offset == -24 and a.reloads[0].destination_offset == -32
    malformed = replace(c, locations=(object(),))
    assert remap_plain_stack_map(replace(original, records=(a, b, malformed)), layout) is None

def test_mir_plain_stackmap_custom_layout_observes_uncached_remaps(monkeypatch):
    from pcc.backend.self_backend_x86_mir_frame import X86MIRFrame, remap_plain_stack_map
    class ObservedLayout(X86MIRFrame):
        def __init__(self):
            super().__init__(64, [], [], [(0, 32, 8)], [], 48, True)
            self.calls = []
        def remap(self, offset):
            self.calls.append(offset)
            return super().remap(offset)
    _, plan = _prepare(CALL_LOOP)
    locations = (PlannedRootLocation(-24, True),)
    reloads = (PlannedManagedReload(-24, -32, 8),)
    a = PlannedSafepoint(1, ".La", 0, locations, reloads=reloads)
    b = PlannedSafepoint(2, ".Lb", 0, locations, reloads=reloads)
    layout = ObservedLayout()
    remapped = remap_plain_stack_map(replace(plan, frame_size=80, records=(a, b)), layout)
    assert remapped is not None
    assert layout.calls == [24, 24, 32, 24, 24, 32]
    assert remapped.records[0].locations is not remapped.records[1].locations
    assert remapped.records[0].reloads is not remapped.records[1].reloads

    original_remap = X86MIRFrame.remap
    patched_calls = []
    def patched_remap(self, offset):
        patched_calls.append(offset)
        return original_remap(self, offset)
    monkeypatch.setattr(X86MIRFrame, "remap", patched_remap)
    exact_layout = X86MIRFrame(64, [], [], [(0, 32, 8)], [], 48, True)
    patched = remap_plain_stack_map(replace(plan, frame_size=80, records=(a, b)), exact_layout)
    assert patched is not None and patched_calls == [24, 24, 32, 24, 24, 32]
    assert patched.records[0].locations is not patched.records[1].locations

def test_mir_packed_clobber_union_deduplicates_repeated_allowed_updates(monkeypatch):
    from pcc.backend import self_backend_x86_mir as planner
    source = TRIPLE + "declare void @callee(i64)\ndefine i64 @f(i64 %a, i64 %b) {\nentry:\n"
    source += "  call void @callee(i64 %b)\n" * 24
    source += "  %x = add i64 %a, %b\n  ret i64 %x\n}\n"
    func, plan = _prepare(source)
    kernel = get_indexed_function_kernel(func)
    mir = planner.build_x86_mir(func, plan)
    assert mir is not None
    # Both integer arguments stay live across each identical call. Every
    # clobber event used to enumerate this same mask even after its bits
    # had already been removed from each allowed-register mask.
    affected = (1 << kernel.value_id("a")) | (1 << kernel.value_id("b"))
    original = planner._bits
    visits = []
    def counted(mask):
        if mask == affected:
            visits.append(mask)
        yield from original(mask)
    monkeypatch.setattr(planner, "_bits", counted)
    packed = planner.allocate_x86_mir(mir, force_packed=True)
    # One visit, for the union of the call masks.
    assert len(visits) == 1
    monkeypatch.setattr(planner, "_bits", original)
    dense = planner.allocate_x86_mir(mir)
    assert packed.allowed == dense.allowed
    assert packed.interference == dense.interference
    assert packed.registers == dense.registers and packed.saved == dense.saved
    for name in ("a", "b"):
        assert packed.allowed[kernel.value_id(name)] & planner.SYSV_ABI.caller_mask == 0


def test_mir_packed_clobber_union_matches_fixed_operand_and_call_masks():
    from pcc.backend import self_backend_x86_mir as planner
    source = TRIPLE + """declare void @callee(i64)
define i64 @f(i64 %a, i64 %b, i64 %c) {
entry:
  call void @callee(i64 %a)
  %shift = shl i64 %a, %b
  %q = udiv i64 %shift, %b
  call void @callee(i64 %q)
  %r = add i64 %q, %c
  ret i64 %r
}
"""
    func, plan = _prepare(source)
    mir = planner.build_x86_mir(func, plan)
    assert mir is not None
    dense = planner.allocate_x86_mir(mir)
    packed = planner.allocate_x86_mir(mir, force_packed=True)
    assert packed.allowed == dense.allowed
    assert packed.interference == dense.interference
    assert packed.registers == dense.registers and packed.saved == dense.saved
    assert packed.instruction_live_after == dense.instruction_live_after


def test_mir_bits_exact_ascending_and_nonnegative():
    import random
    import pytest
    from pcc.backend import self_backend_x86_mir as planner
    cases = [0, 1, (1 << 256) - 1, 1 << 256, 1 << 41628,
             (1 << 255) | (1 << 256) | (1 << 511) | (1 << 512) | 1,
             (1 << 41628) | (1 << 4095) | (1 << 4096) | (1 << 256) | 1]
    rng = random.Random(4479)
    for width, density in [(255, 90), (1025, 100), (41629, 1), (41629, 1650)]:
        mask = 0
        for _ in range(density):
            mask |= 1 << rng.randrange(width)
        cases.append(mask)
    for mask in cases:
        assert tuple(planner._bits(mask)) == tuple(
            number for number, digit in enumerate(reversed(bin(mask)[2:])) if digit == "1")
    with pytest.raises(ValueError):
        tuple(planner._bits(-1))


def test_mir_frame_overlap_is_that_of_some_range():
    import random
    from pcc.backend import self_backend_x86_mir as planner
    rng = random.Random(17)
    for _ in range(300):
        ranges = [(begin, begin + rng.randrange(9)) for begin in
                  (rng.randrange(60) for _ in range(rng.randrange(7)))]
        starts, ends = planner._join_ranges(ranges)
        assert all(end < begin for end, begin in zip(ends, starts[1:]))
        for low in range(64):
            for high in range(low + 1, low + 10):
                assert planner._overlaps(low, high, starts, ends) == any(
                    low < end and begin < high for begin, end in ranges), (ranges, low, high)


def test_mir_sparse_csr_packed_iterator_preserves_dense_color_and_edges(monkeypatch):
    from pcc.backend import self_backend_x86_mir as planner
    source = TRIPLE + "define i64 @f(i64 %a, i64 %b) {\nentry:\n"
    for i in range(300):
        source += f"  %v{i} = add i64 %a, {i}\n"
    for i in range(300):
        source += f"  %s{i} = add i64 " + ("%b" if i == 0 else f"%s{i-1}") + f", %v{i}\n"
    source += "  ret i64 %s299\n}\n"
    func, plan = _prepare(source)
    mir = planner.build_x86_mir(func, plan)
    assert mir is not None
    dense = planner.allocate_x86_mir(mir)
    original = planner._bits
    wide = []
    def counted(mask):
        if mask.bit_length() > 256:
            wide.append(mask.bit_count())
        yield from original(mask)
    monkeypatch.setattr(planner, "_bits", counted)
    packed = planner.allocate_x86_mir(mir, force_packed=True)
    assert wide and packed.interference == dense.interference
    assert packed.allowed == dense.allowed
    assert packed.registers == dense.registers and packed.saved == dense.saved
    assert packed.instruction_live_after == dense.instruction_live_after


def _wide_retirement_lowerer():
    from pcc.backend.self_backend_x86_mir import X86MIRValue, X86MIRFunction, X86MIRAllocation
    from pcc.backend.self_backend_x86_mir_emit import Lowerer
    func, plan = _prepare(CALL_LOOP)
    count = 2048
    registers = [-1] * count
    for value, reg in ((0,12), (1,13), (2,13), (3,14), (4,15), (6,12), (2047,3)):
        registers[value] = reg
    values = tuple(X86MIRValue(i, 0, 8, i < 6, 16 if i in (5,7) else 8, False, True)
                   for i in range(count))
    mir = X86MIRFunction(values, (), (), {}, {}, (3,), {}, (), ())
    allocation = X86MIRAllocation(tuple(registers), (), (), (), (), (), (), ())
    return Lowerer(func, plan, mir, allocation)


def test_mir_register_only_retirement_avoids_full_live_set_scan(monkeypatch):
    from pcc.backend import self_backend_x86_mir_emit as emit
    lowerer = _wide_retirement_lowerer()
    live = (1 << 6) | (1 << 2047)
    calls = []
    original = emit._bits
    def observed(mask):
        calls.append(mask)
        return original(mask)
    monkeypatch.setattr(emit, '_bits', observed)
    assert lowerer.retire((0,1,2,3,4,1), live, {15}) == ['  mov r13d, 0']
    assert calls == []
    # Immutable source tuple identity owns the mask cache; replacement must
    # never use the previous physical-register assignment.
    registers = list(lowerer.allocation.registers)
    registers[6] = 13
    lowerer.allocation.registers = tuple(registers)
    assert lowerer.retire((0,1,2,3,4,1), live, {15}) == ['  mov r12d, 0']
    assert calls == []


def test_mir_register_only_retirement_mixed_spill_and_invalid_domain_fall_back(monkeypatch):
    import pytest
    from pcc.backend import self_backend_x86_mir_emit as emit
    lowerer = _wide_retirement_lowerer()
    original = emit._bits
    calls = []
    def observed(mask):
        calls.append(mask)
        return original(mask)
    monkeypatch.setattr(emit, '_bits', observed)
    live = (1 << 7) | (1 << 2047)
    # Value 5's pointer spill overlaps live value 7; it must not be zeroed.
    assert lowerer.retire((1,5), live) == ['  mov r13d, 0']
    assert calls == [live]
    invalid = 1 << 2048
    with pytest.raises(IndexError):
        lowerer.retire((1,), invalid)
    assert calls[-1] == invalid


def test_mir_register_only_retirement_custom_register_tuple_falls_back(monkeypatch):
    from pcc.backend import self_backend_x86_mir_emit as emit
    lowerer = _wide_retirement_lowerer()
    class CustomRegisters(tuple):
        pass
    lowerer.allocation.registers = CustomRegisters(lowerer.allocation.registers)
    original = emit._bits
    calls = []
    def observed(mask):
        calls.append(mask)
        return original(mask)
    monkeypatch.setattr(emit, '_bits', observed)
    live = (1 << 6) | (1 << 2047)
    assert lowerer.retire((0,1,2,3,4,1), live, {15}) == ['  mov r13d, 0']
    assert calls == [live]


def test_mir_register_only_retirement_custom_allocation_field_observation():
    from pcc.backend.self_backend_x86_mir import X86MIRAllocation
    lowerer = _wide_retirement_lowerer()
    original = lowerer.allocation
    reads = []
    class ObservedAllocation(X86MIRAllocation):
        def __getattribute__(self, name):
            if name == 'registers':
                reads.append(name)
            return super().__getattribute__(name)
    lowerer.allocation = ObservedAllocation(original.registers, original.interference,
        original.allowed, original.live_in, original.live_out, original.saved,
        original.instruction_live_after, original.block_body_live)
    live = (1 << 6) | (1 << 2047)
    assert lowerer.retire((0,1,2,3,4,1), live, {15}) == ['  mov r13d, 0']
    # Five dying operands, two live set rows, five final retirement reads.
    # The rejected private representation must not read custom fields itself.
    assert len(reads) == 12


def test_mir_register_only_retirement_custom_lowerer_never_calls_new_helper():
    from pcc.backend.self_backend_x86_mir_emit import Lowerer
    original = _wide_retirement_lowerer()
    class CustomLowerer(Lowerer):
        def _register_retirement_masks(self, live_after):
            raise AssertionError('private helper observed on custom route')
    custom = CustomLowerer.__new__(CustomLowerer)
    for name in Lowerer.__slots__:
        setattr(custom, name, getattr(original, name))
    live = (1 << 6) | (1 << 2047)
    assert custom.retire((0,1,2,3,4,1), live, {15}) == ['  mov r13d, 0']


@pytest.mark.parametrize("target, typed", (
    ("x86_64-unknown-linux-gnu", True), ("x86_64-pc-windows-msvc", True),
    ("aarch64-unknown-linux-gnu", False), ("arm64-apple-darwin", False),
))
@pytest.mark.parametrize("application", (None, "0", "1"))
def test_runtime_objects_use_the_typed_route_on_every_x86_64_target(tmp_path, monkeypatch, target, typed, application):
    import os
    from pcc.frontends.python import owned_runtime_build as build
    from pcc.backend import owned_object_emit
    from pcc.tools import runtime_archive_provenance
    keys = ("PCC_SELF_X86_TYPED_MIR", "PCC_SELF_X86_TYPED_MIR_COMPACT")
    for key in keys:
        if application is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, application)
    before = {key: os.environ.get(key) for key in keys}
    # The application's own choice names neither another archive nor another receipt.
    config = build.runtime_build_config()
    assert set(config) == {"threads", "refcount"}
    seen = []
    def emit(_ir, _target, *, x86_runtime_module=""):
        assert {key: os.environ.get(key) for key in keys} == before
        seen.append(x86_runtime_module)
        return b"owned-object"
    monkeypatch.setattr(owned_object_emit, "emit_owned_object", emit)
    monkeypatch.setattr(runtime_archive_provenance, "write_pcc_python_receipt", lambda **kw: None)
    source, ir, obj = tmp_path / "unit.py", tmp_path / "unit.ll", tmp_path / "unit.o"
    source.write_text("")
    ir.write_text("test")
    def run():
        return build._emit_runtime_module_object(
            "unit", str(source), str(ir), str(obj), "test", target, str(tmp_path), config, None, None)
    assert run() == b"owned-object"
    assert seen == ["unit" if typed else ""]
    assert {key: os.environ.get(key) for key in keys} == before
    def failed(_ir, _target, *, x86_runtime_module=""):
        assert {key: os.environ.get(key) for key in keys} == before
        assert x86_runtime_module == ("unit" if typed else "")
        raise ValueError("emitter failure")
    monkeypatch.setattr(owned_object_emit, "emit_owned_object", failed)
    with pytest.raises(ValueError, match="emitter failure"):
        run()
    assert {key: os.environ.get(key) for key in keys} == before


@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc"])
@pytest.mark.parametrize("passes", ["off", "strip-trailing-whitespace"])
def test_runtime_mir_is_local_to_the_emission(monkeypatch, target, passes):
    from pcc.backend import self_backend_x86_64_linux as backend
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.runtime_object_step import emit_runtime_object

    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR", "0")
    monkeypatch.setenv("PCC_SELF_X86_TYPED_MIR_COMPACT", "0")
    monkeypatch.setenv("PCC_SELF_TARGET_PASSES", passes)
    monkeypatch.setenv("PCC_SELF_TARGET_PASS_TRANSPORT", "text")
    prepared = backend._emit_prepared_x86_64_module
    modes = []

    def observe(*args, **kwargs):
        modes.append((backend._X86_TYPED_MIR, backend._X86_TYPED_MIR_COMPACT,
                      kwargs["private_runtime_atomics"]))
        return prepared(*args, **kwargs)

    monkeypatch.setattr(backend, "_emit_prepared_x86_64_module", observe)
    source = "define i64 @unit(i64 %n) {\nentry:\n  ret i64 %n\n}\n"
    emit_owned_object(source, target)
    emit_runtime_object(source, target, "py_list")
    emit_owned_object(source, target)
    assert modes == [(False, False, False), (True, True, "linux" in target), (False, False, False)]
