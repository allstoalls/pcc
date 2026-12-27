"""A direct indexed branch can retain a literal i1, unlike the text parser."""
import platform
import subprocess
import sys

import pytest

from pcc.backend import elf_x86_64 as elf
from pcc.backend import target_objects
from pcc.backend.owned_elf_link import assemble
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.ir import ir


def _literal_branch(monkeypatch, triple, cond):
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    module = ir.Module(name="constant-branch")
    module.triple = triple
    module._direct_indexed_passes = ("mem2reg", "sroa")
    i32 = ir.IntType(32)
    fn = ir.Function(module, ir.FunctionType(i32, []), name="main")
    entry = fn.append_basic_block("entry")
    other = fn.append_basic_block("other")
    join = fn.append_basic_block("join")
    b = ir.IRBuilder(entry)
    # A flag of its own is settled, and its branch with it
    # (indexed_flags.py). One in a record becomes a literal here.
    flags = b.alloca(ir.LiteralStructType([ir.IntType(1), ir.IntType(1)]), name="flags")
    flag = b.gep(flags, [ir.Constant(i32, 0), ir.Constant(i32, 1)], name="flag")
    b.store(ir.Constant(ir.IntType(1), cond), flag)
    b.cbranch(b.load(flag, name="condition"), join, other)
    b.position_at_end(other)
    b.branch(join)
    b.position_at_end(join)
    selected = b.phi(i32, name="selected")
    ir.IRBuilder_add_incoming(selected, ir.Constant(i32, 42), entry)
    ir.IRBuilder_add_incoming(selected, ir.Constant(i32, 17), other)
    b.ret(selected)
    direct = module.direct_indexed_module()
    assert module._direct_indexed_fallback_records == 0
    kernel = get_indexed_function_kernel(direct.functions[0])
    assert kernel.diagnostic_terminator(0).data == (str(cond), "join", "other")
    return direct


@pytest.mark.parametrize("cond", [0, 1])
@pytest.mark.parametrize("triple", ["x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc"])
def test_direct_literal_branch_emits_both_phi_edges(monkeypatch, triple, cond):
    module = _literal_branch(monkeypatch, triple, cond)
    image = target_objects.emit_x86_64_streamed_module(module).encode_object()
    assert image.startswith(b"\x64\x86" if "windows" in triple else b"\x7fELF")


@pytest.mark.pcc_gate(
    probe=lambda: sys.platform.startswith("linux")
    and platform.machine() in ("x86_64", "amd64"),
)
@pytest.mark.parametrize("cond, expected", [(0, 17), (1, 42)])
def test_direct_literal_branch_selects_its_phi_input(tmp_path, monkeypatch, cond, expected):
    triple = "x86_64-unknown-linux-gnu"
    module = _literal_branch(monkeypatch, triple, cond)
    image = target_objects.emit_x86_64_streamed_module(module).encode_object()
    startup = assemble(""".intel_syntax noprefix
.text
.globl _start
.type _start, @function
_start:
  call main
  mov edi, eax
  mov eax, 60
  syscall
.size _start, .-_start
.section .note.GNU-stack,"",@progbits
""", triple)
    binary = tmp_path / "literal-branch"
    binary.write_bytes(elf.link_static_executable([elf.parse_relocatable(image), startup]))
    binary.chmod(0o755)
    result = subprocess.run([str(binary)], capture_output=True, timeout=5)
    assert result.returncode == expected
    assert result.stdout == result.stderr == b""
