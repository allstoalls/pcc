"""Actual owned binary64 cube root against independent Linux libm."""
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
def test_cbrt_actual_owned_provider_and_consumer_abi(tmp_path, target):
    text, payload = _numeric(tmp_path, target)
    obj = parse_relocatable(payload)
    defined = {s.name for s in obj.symbols if s.section_index}
    undefined = {s.name for s in obj.symbols if s.name and not s.section_index}
    assert "cbrt" in defined and undefined == {"pcc_errno_set"}
    assert "define double @cbrt(double " in text or "define external double @cbrt(double " in text
    evaluator = CEvaluator(target_triple=target, backend="self")
    units = evaluator.compile_translation_units(
        [TranslationUnit("cbrt_consumer.c", None,
          "#include <math.h>\ndouble consumer(double x){return cbrt(x);}")],
        use_compile_cache=False, use_system_cpp=False, frontend_opt_level=0)
    ir = units[0][1]
    assert "call double (double) @cbrt(double " in ir or "call double @cbrt(double " in ir


def vectors():
    # Every binary64 exponent field, both signs distributed across exact
    # powers, adjacent boundaries, random significands and subnormals.
    values = {0, 1, 2, 3, 0x000ffffffffffffe, 0x000fffffffffffff,
              0x0010000000000000, 0x0010000000000001,
              0x7fefffffffffffff, 0x7ff0000000000000,
              0x7ff8000000000042, 0x7ff0000000000042}
    for e in range(1, 2047):
        values.add((e << 52) | (0 if e % 3 == 0 else 0x5555555555555 if e % 3 == 1 else 0xfffffffffffff))
    for e in range(-1074, 1024, 3):
        value = math.ldexp(1.0, e)
        values.add(struct.unpack("<Q", struct.pack("<d", value))[0])
    for number in (1, 2, 3, 4, 5, 7, 10, 31, 100, 127, 255, 1023):
        values.add(struct.unpack("<Q", struct.pack("<d", float(number ** 3)))[0])
    rng = random.Random(0xC0B37)
    for _ in range(512):
        values.add(rng.randrange(0x7ff0000000000000))
    signed = sorted(values | {v | (1 << 63) for v in values})
    return [(raw, mode) for raw in signed for mode in (0, 0x2000, 0x4000, 0x6000)]


REFERENCE = r"""
#include <errno.h>
#include <fenv.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <xmmintrin.h>
int main(void) {
    double (*volatile fn)(double)=cbrt;
    uint64_t row[2], result[3];
    const int modes[]={FE_TONEAREST,FE_DOWNWARD,FE_UPWARD,FE_TOWARDZERO};
    while(fread(row,sizeof(row),1,stdin)==1) {
        double x,y;
        memcpy(&x,&row[0],8);
        if(fesetround(modes[(row[1]>>13)&3]) || feclearexcept(FE_ALL_EXCEPT)) return 2;
        _mm_setcsr(0x1f80|(unsigned)row[1]);
        errno=123;
        y=fn(x);
        memcpy(&result[0],&y,8);
        result[1]=errno;result[2]=_mm_getcsr()&63;
        if(fwrite(result,sizeof(result),1,stdout)!=1)return 3;
    }
    return ferror(stdin)?4:0;
}
"""


def _reference(tmp_path, rows):
    source=tmp_path/"cbrt-reference.c"
    source.write_text(REFERENCE)
    compiler=shutil.which(os.environ.get("CC","cc"))
    assert compiler is not None
    executable=tmp_path/"cbrt-reference"
    built=subprocess.run([compiler,"-std=c11","-O0","-fno-builtin","-frounding-math",
                          str(source),"-lm","-o",str(executable)],capture_output=True,timeout=30)
    assert built.returncode==0,(built.stdout,built.stderr)
    encoded=b"".join(struct.pack("<QQ",*row) for row in rows)
    run=subprocess.run([str(executable)],input=encoded,capture_output=True,timeout=20)
    assert (run.returncode,run.stderr)==(0,b"")
    assert len(run.stdout)==len(rows)*24
    (tmp_path/"cbrt-reference.bin").write_bytes(run.stdout)
    return list(struct.iter_unpack("<QQQ",run.stdout))


def _startup(rows):
    lines=[".intel_syntax noprefix",".text",".globl _start","_start:",
           "  and rsp, -16","  sub rsp, 32","  lea r12, vectors[rip]",
           "  lea r13, vectors_end[rip]","  lea r14, observed_errno[rip]",
           "loop_begin:","  cmp r12, r13","  je loop_end",
           "  mov DWORD PTR [r14], 123",
           "  mov eax, DWORD PTR [r12 + 8]","  or eax, 8064",
           "  mov DWORD PTR [rsp + 24], eax","  ldmxcsr DWORD PTR [rsp + 24]",
           "  mov rax, QWORD PTR [r12]","  movq xmm0, rax","  call cbrt",
           "  movsd QWORD PTR [rsp], xmm0","  stmxcsr DWORD PTR [rsp + 24]",
           "  mov eax, DWORD PTR [rsp + 24]","  and eax, 63",
           "  mov QWORD PTR [rsp + 16], rax","  mov eax, DWORD PTR [r14]",
           "  mov QWORD PTR [rsp + 8], rax",
           "  mov eax, 1","  mov edi, 1","  mov rsi, rsp","  mov edx, 24","  syscall",
           "  add r12, 16","  jmp loop_begin","loop_end:",
           "  mov eax, 60","  xor edi, edi","  syscall",
           ".section .rodata","vectors:"]
    for raw,mode in rows:
        lines.append("  .quad "+str(raw));lines.append("  .quad "+str(mode))
    lines.append("vectors_end:")
    return "\n".join(lines)+"\n"


def _ordered(raw):
    return (~raw & ((1<<64)-1)) if raw>>63 else raw | (1<<63)


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: sys.platform.startswith("linux") and platform.machine() in ("x86_64","amd64"))
def test_cbrt_owned_static_reference_and_stock_link(tmp_path, monkeypatch):
    rows=vectors()
    reference=_reference(tmp_path,rows)
    _,numeric=_numeric(tmp_path,TARGETS[0])
    with monkeypatch.context() as guard:
        def forbidden(*args,**kwargs):pytest.fail("owned CBRt used external compiler/linker")
        guard.setattr(subprocess,"Popen",forbidden)
        errno=_owned_c(ERRNO_SINK,"cbrt_errno_sink.c")
        observer=emit_relocatable(assemble_file(_startup(rows)))
        image=link_static_executable([parse_relocatable(x) for x in (observer,errno,numeric)])
        stock_start=emit_relocatable(assemble_file(".intel_syntax noprefix\n.text\n.globl _start\n_start:\n call main\n mov edi,eax\n mov eax,60\n syscall\n"))
        stock_source=_stock_template().format(prefix="#include <math.h>",func="cbrt")
        stock=_owned_c(stock_source,"stock_cbrt.c")
        stock_image=link_static_executable([parse_relocatable(x) for x in (stock_start,stock,errno,numeric)])
        (tmp_path/"stock_cbrt").write_bytes(stock_image)
        (tmp_path/"stock_cbrt.c").write_text(stock_source)
    executable=tmp_path/"cbrt-owned"
    executable.write_bytes(image);executable.chmod(0o755)
    result=subprocess.run([str(executable)],capture_output=True,timeout=20)
    (tmp_path/"cbrt-owned.bin").write_bytes(result.stdout)
    assert (result.returncode,result.stderr)==(0,b"")
    assert len(result.stdout)==len(rows)*24
    actual=list(struct.iter_unpack("<QQQ",result.stdout))
    # Not a correctly-rounded libm proof: tolerance follows the existing
    # inverse-trig 4-ULP contract. Check actual exception boundaries,
    # without claiming exact FE_INEXACT/denormal-operand bits across all rows.
    max_ulp=0
    for (raw,mode),(wanted,expected_errno,expected_flags),(got,errno_value,flags) in zip(rows,reference,actual):
        context=(hex(raw),hex(mode),hex(wanted),hex(got),expected_flags,flags)
        assert errno_value==expected_errno==123,context
        assert (flags&0x1d)==(expected_flags&0x1d),context
        magnitude=raw&0x7fffffffffffffff
        if magnitude==0 or magnitude>=0x7ff0000000000000:
            assert got==wanted,context
        else:
            assert (got>>63)==(raw>>63),context
            # Every nonzero finite binary64 cube root is normal.
            assert 0 < ((got>>52)&2047) < 2047,context
            diff=abs(_ordered(got)-_ordered(wanted));max_ulp=max(max_ulp,diff)
            assert diff<=4,context
    print("CBRT rows",len(rows),"max ULP",max_ulp,"reference sha",hashlib.sha256((tmp_path/"cbrt-reference.bin").read_bytes()).hexdigest(),
          "owned sha",hashlib.sha256(result.stdout).hexdigest())
