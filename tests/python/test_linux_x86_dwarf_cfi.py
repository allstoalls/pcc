"""The native assembler publishes relocatable ELF unwind metadata."""

import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import sys

import pytest

from pcc.backend import elf_x86_64 as elf
from pcc.backend import x86_64_asm_driver as assembler
from pcc.backend.x86_64_encode import X86EncodeError


HEADER = ".intel_syntax noprefix\n.text\n"
BODY = """.cfi_startproc
  push rbp
.cfi_def_cfa_offset 16
.cfi_offset 6, -16
  mov rbp, rsp
.cfi_def_cfa_register 6
  call callback
  pop rbp
.cfi_def_cfa 7, 8
.cfi_restore 6
  ret
.cfi_endproc
"""


def test_frame_rows_use_final_pc_and_local_relocation_with_multiple_functions():
    body = HEADER + "first:\n" + BODY + ".p2align 4\nsecond:\n" + BODY
    obj = assembler.assemble_file(body)
    parsed = elf.parse_relocatable(elf.emit_relocatable(obj))
    text = next(section for section in parsed.sections if section.name == ".text")
    cfi = next(section for section in parsed.sections if section.name == ".eh_frame")
    assert cfi.flags == elf.SHF_ALLOC and cfi.align == 8
    assert len(cfi.relocations) == len(text.relocations) == 2
    for index, rel in enumerate(cfi.relocations):
        assert rel.type == elf.R_X86_64_PC32 and rel.addend == 0
        func = parsed.symbols[rel.symbol_index]
        assert func.binding == elf.STB_LOCAL
        assert func.value == index * 16
        assert int.from_bytes(cfi.data[rel.offset - 4:rel.offset], "little") == rel.offset - 4
        assert int.from_bytes(cfi.data[rel.offset + 4:rel.offset + 8], "little") == 11


@pytest.mark.parametrize("body", (
    ".cfi_def_cfa 7, 8\n",
    ".cfi_startproc\nret\n",
    ".cfi_startproc\nret\n.cfi_remember_state\n.cfi_endproc\n",
    ".cfi_startproc\n.cfi_startproc\nret\n.cfi_endproc\n",
    ".cfi_startproc\n.cfi_restore_state\nret\n.cfi_endproc\n",
    ".cfi_startproc\n.cfi_offset 6, -3\nret\n.cfi_endproc\n",
    ".cfi_startproc\n.cfi_def_cfa 17, 8\nret\n.cfi_endproc\n",
    ".cfi_startproc\n.cfi_personality 0x9b, personality\nret\n.cfi_endproc\n",
    ".cfi_startproc\n.data\n.text\nret\n.cfi_endproc\n",
))
def test_invalid_or_unproven_frame_directives_are_rejected(body):
    with pytest.raises(X86EncodeError, match="CFI|expected integer"):
        assembler.assemble_file(HEADER + body)


_THROWER = """
#include <new>
#include <stdexcept>
int trace = 0;
struct Guard { ~Guard() { trace = trace * 10 + 2; } };
extern "C" void normal() { trace = trace * 10 + 3; }
extern "C" void alloc_fail() {
    Guard guard;
    trace = trace * 10 + 1;
    throw std::bad_alloc();
}
extern "C" void runtime_fail() {
    Guard guard;
    trace = trace * 10 + 1;
    throw std::runtime_error("native unwind witness");
}
"""
_CATCHER = """
#include <new>
#include <stdexcept>
#include <cstring>
extern int trace;
extern "C" void pcc_frame(void (*)());
extern "C" void normal();
extern "C" void alloc_fail();
extern "C" void runtime_fail();
int main(int argc, char **) {
    pcc_frame(normal);
    if (trace != 3) return 1;
    if (argc > 1) return 0;
    trace = 0;
    try { pcc_frame(alloc_fail); return 2; }
    catch (const std::bad_alloc &) { if (trace != 12) return 3; }
    catch (const std::exception &) { return 4; }
    trace = 0;
    try { pcc_frame(runtime_fail); return 5; }
    catch (const std::bad_alloc &) { return 6; }
    catch (const std::exception &ex) {
        if (trace != 12 || std::strcmp(ex.what(), "native unwind witness")) return 7;
    }
}
"""


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != "linux" or platform.machine() != "x86_64",
                    reason="ELF SysV x86-64")
def test_exceptions_cross_an_owned_compiled_frame_only_if_its_cfi_is_available(tmp_path):
    # The compiler and assembler for the middle frame are PCC. The hosted
    # ends supply a real Itanium ABI oracle, not a PCC runtime dependency.
    import resource
    cxx = shutil.which("g++")
    if not cxx:
        pytest.skip("requires a hosted C++ unwinder oracle")
    root = Path(__file__).resolve().parents[2]
    middle = tmp_path / "middle.cpp"
    middle.write_text('using Callback = void (*)();\n'
                      'extern "C" void pcc_frame(Callback cb) { cb(); }\n')
    (tmp_path / "thrower.cpp").write_text(_THROWER)
    (tmp_path / "catcher.cpp").write_text(_CATCHER)
    subprocess.run([cxx, "-O2", "-fPIE", "-c", "thrower.cpp", "catcher.cpp"],
                   cwd=tmp_path, capture_output=True, check=True, timeout=30)
    code = []
    for enabled in ("0", "1"):
        env = dict(os.environ, PYTHONPATH=str(root), PCC_NO_AUTO_PCC1="1",
                   PCC_SELF_X86_64_UNWIND_TABLES=enabled,
                   PCC_SELF_X86_TYPED_MIR="0", PCC_SELF_X86_TYPED_MIR_COMPACT="0",
                   CC="/nonexistent", CXX="/nonexistent")
        result = subprocess.run(
            [sys.executable, "-m", "pcc.tools.meson_cc", "cpp", "-O2",
             "-c", "middle.cpp", "-o", "middle.o"],
            cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 0, (result.stdout, result.stderr)
        obj = elf.parse_relocatable((tmp_path / "middle.o").read_bytes())
        assert any(section.name == ".eh_frame" for section in obj.sections) == (enabled == "1")
        code.append(next(section.data for section in obj.sections if section.name == ".text"))
        subprocess.run([cxx, "-pie", "catcher.o", "middle.o", "thrower.o", "-o", "witness"],
                       cwd=tmp_path, capture_output=True, check=True, timeout=30)
        witness = str(tmp_path / "witness")
        subprocess.run([witness, "normal"], env={"PATH": "/nonexistent"},
                       capture_output=True, check=True, timeout=5)
        result = subprocess.run([witness], env={"PATH": "/nonexistent"},
                                capture_output=True, timeout=5,
                                preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CORE, (0, 0)))
        if enabled == "0":
            assert result.returncode == -signal.SIGABRT
            assert b"std::bad_alloc" in result.stderr
        else:
            assert result.returncode == 0, result.stderr
    assert code[0] == code[1], "opt-in metadata must not change executable instructions"
