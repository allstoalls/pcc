"""Actual owned binary64 next representable neighbor against independent Linux libm."""
import hashlib
import math
import os
import platform
import random
import shutil
import struct
import subprocess
import sys

import pytest

from pcc.backend.elf_x86_64 import emit_relocatable, link_static_executable, parse_relocatable
from pcc.backend.x86_64_asm_driver import assemble_file
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from tests.python.test_freestanding_inverse_trig import (
    TARGETS, ERRNO_SINK, _numeric, _owned_c, _stock_template,
)


@pytest.mark.parametrize("target", TARGETS)
def test_nextafter_actual_owned_provider_and_consumer_abi(tmp_path, target):
    text, payload = _numeric(tmp_path, target)
    obj = parse_relocatable(payload)
    defined = {s.name for s in obj.symbols if s.section_index}
    undefined = {s.name for s in obj.symbols if s.name and not s.section_index}
    assert "nextafter" in defined and undefined == {"pcc_errno_set"}
    assert any("@nextafter(double " in line and line.count("double ") >= 3 for line in text.splitlines() if line.startswith("define"))
    evaluator = CEvaluator(target_triple=target, backend="self")
    units = evaluator.compile_translation_units(
        [TranslationUnit("nextafter_consumer.c", None,
          "#include <math.h>\ndouble consumer(double x,double y){return nextafter(x,y);}")],
        use_compile_cache=False, use_system_cpp=False, frontend_opt_level=0)
    ir = units[0][1]
    assert "call double (double, double) @nextafter(double " in ir or "call double @nextafter(double " in ir


def vectors():
    values = [0, 1, 2, 0x000fffffffffffff, 0x0010000000000000,
              0x0010000000000001, 0x3fefffffffffffff, 0x3ff0000000000000,
              0x4000000000000000, 0x7feffffffffffffe, 0x7fefffffffffffff,
              0x7ff0000000000000, 0x7ff8000000000042, 0x7ff0000000000042]
    values += [x | (1 << 63) for x in values]
    pairs = {(x, y) for x in values for y in values}
    rng = random.Random(0x4e455854)
    for _ in range(1024):
        x = rng.randrange(1 << 64)
        pairs.add((x, rng.randrange(1 << 64)))
        pairs.add((x, x))
        pairs.add((x, x ^ (1 << 63)))
    return [(x,y,mode) for x,y in sorted(pairs) for mode in (0,0x2000,0x4000,0x6000)]


REFERENCE = r"""
#include <errno.h>
#include <fenv.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <xmmintrin.h>
int main(void) {
    double (*volatile fn)(double,double)=nextafter;
    uint64_t row[3], result[3];
    const int modes[]={FE_TONEAREST,FE_DOWNWARD,FE_UPWARD,FE_TOWARDZERO};
    while(fread(row,sizeof(row),1,stdin)==1) {
        double x,y,z;
        memcpy(&x,&row[0],8);
        memcpy(&y,&row[1],8);
        if(fesetround(modes[(row[2]>>13)&3]) || feclearexcept(FE_ALL_EXCEPT)) return 2;
        _mm_setcsr(0x1f80|(unsigned)row[2]);
        errno=123;
        z=fn(x,y);
        memcpy(&result[0],&z,8);
        result[1]=errno;result[2]=_mm_getcsr()&63;
        if(fwrite(result,sizeof(result),1,stdout)!=1)return 3;
    }
    return ferror(stdin)?4:0;
}
"""


def _reference(tmp_path, rows):
    source=tmp_path/"nextafter-reference.c"
    source.write_text(REFERENCE)
    compiler=shutil.which(os.environ.get("CC","cc"))
    assert compiler is not None
    executable=tmp_path/"nextafter-reference"
    built=subprocess.run([compiler,"-std=c11","-O0","-fno-builtin","-frounding-math",
                          str(source),"-lm","-o",str(executable)],capture_output=True,timeout=30)
    assert built.returncode==0,(built.stdout,built.stderr)
    encoded=b"".join(struct.pack("<QQQ",*row) for row in rows)
    run=subprocess.run([str(executable)],input=encoded,capture_output=True,timeout=20)
    assert (run.returncode,run.stderr)==(0,b"")
    assert len(run.stdout)==len(rows)*24
    (tmp_path/"nextafter-reference.bin").write_bytes(run.stdout)
    return list(struct.iter_unpack("<QQQ",run.stdout))


def _startup(rows):
    lines=[".intel_syntax noprefix",".text",".globl _start","_start:",
           "  and rsp, -16","  sub rsp, 32","  lea r12, vectors[rip]",
           "  lea r13, vectors_end[rip]","  lea r14, observed_errno[rip]",
           "loop_begin:","  cmp r12, r13","  je loop_end",
           "  mov DWORD PTR [r14], 123",
           "  mov eax, DWORD PTR [r12 + 16]","  or eax, 8064",
           "  mov DWORD PTR [rsp + 24], eax","  ldmxcsr DWORD PTR [rsp + 24]",
           "  mov rax, QWORD PTR [r12]","  movq xmm0, rax","  mov rax, QWORD PTR [r12 + 8]","  movq xmm1, rax","  call nextafter",
           "  movsd QWORD PTR [rsp], xmm0","  stmxcsr DWORD PTR [rsp + 24]",
           "  mov eax, DWORD PTR [rsp + 24]","  and eax, 63",
           "  mov QWORD PTR [rsp + 16], rax","  mov eax, DWORD PTR [r14]",
           "  mov QWORD PTR [rsp + 8], rax",
           "  mov eax, 1","  mov edi, 1","  mov rsi, rsp","  mov edx, 24","  syscall",
           "  add r12, 24","  jmp loop_begin","loop_end:",
           "  mov eax, 60","  xor edi, edi","  syscall",
           ".section .rodata","vectors:"]
    for x,y,mode in rows:
        lines.append("  .quad "+str(x));lines.append("  .quad "+str(y));lines.append("  .quad "+str(mode))
    lines.append("vectors_end:")
    return "\n".join(lines)+"\n"


def _ordered(raw):
    return (~raw & ((1<<64)-1)) if raw>>63 else raw | (1<<63)


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: sys.platform.startswith("linux") and platform.machine() in ("x86_64","amd64"))
def test_nextafter_owned_static_reference_and_stock_link(tmp_path, monkeypatch):
    rows=vectors()
    reference=_reference(tmp_path,rows)
    _,numeric=_numeric(tmp_path,TARGETS[0])
    with monkeypatch.context() as guard:
        def forbidden(*args,**kwargs):pytest.fail("owned NEXTAFTER used external compiler/linker")
        guard.setattr(subprocess,"Popen",forbidden)
        errno=_owned_c(ERRNO_SINK,"nextafter_errno_sink.c")
        observer=emit_relocatable(assemble_file(_startup(rows)))
        image=link_static_executable([parse_relocatable(x) for x in (observer,errno,numeric)])
        stock_start=emit_relocatable(assemble_file(".intel_syntax noprefix\n.text\n.globl _start\n_start:\n call main\n mov edi,eax\n mov eax,60\n syscall\n"))
        stock_source=_stock_template().format(prefix="#include <math.h>",func="nextafter")
        stock=_owned_c(stock_source,"stock_nextafter.c")
        stock_image=link_static_executable([parse_relocatable(x) for x in (stock_start,stock,errno,numeric)])
        (tmp_path/"stock_nextafter").write_bytes(stock_image)
        (tmp_path/"stock_nextafter.c").write_text(stock_source)
    executable=tmp_path/"nextafter-owned"
    executable.write_bytes(image);executable.chmod(0o755)
    result=subprocess.run([str(executable)],capture_output=True,timeout=20)
    (tmp_path/"nextafter-owned.bin").write_bytes(result.stdout)
    assert (result.returncode,result.stderr)==(0,b"")
    assert len(result.stdout)==len(rows)*24
    actual=list(struct.iter_unpack("<QQQ",result.stdout))
    # Exact result and standard IEEE exception bits in all rounding modes.
    # MXCSR bit 1 (denormal operand) is implementation-specific, not a C
    # floating exception. Every other status bit is observed, incl INEXACT.
    def is_nan(raw):
        return (raw & 0x7ff0000000000000) == 0x7ff0000000000000 and raw & 0xfffffffffffff != 0
    for (x,y,mode),(wanted,expected_errno,expected_flags),(got,errno_value,flags) in zip(rows,reference,actual):
        context=(hex(x),hex(y),hex(mode),hex(wanted),hex(got),expected_errno,errno_value,expected_flags,flags)
        assert errno_value==expected_errno,context
        assert flags&0x3d == expected_flags&0x3d,context
        if is_nan(x) and is_nan(y):
            # The two input NaN payloads need not have a specified precedence.
            assert is_nan(got) and got & 0x8000000000000,context
        else:
            assert got==wanted,context
    print("NEXTAFTER rows",len(rows),"reference sha",hashlib.sha256((tmp_path/"nextafter-reference.bin").read_bytes()).hexdigest(),
          "owned sha",hashlib.sha256(result.stdout).hexdigest())
