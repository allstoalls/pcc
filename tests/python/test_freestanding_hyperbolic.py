"""Actual owned binary64 expm1 and hyperbolic sine/cosine/tangent against independent Linux libm."""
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
from tests.python.math_flags import fixed_flags
from tests.python.test_freestanding_inverse_trig import (
    TARGETS, ERRNO_SINK, _numeric, _owned_c, _stock_template,
)


@pytest.mark.parametrize("target", TARGETS)
def test_hyperbolic_actual_owned_provider_and_consumer_abi(tmp_path, target):
    text, payload = _numeric(tmp_path, target)
    obj = parse_relocatable(payload)
    defined = {s.name for s in obj.symbols if s.section_index}
    undefined = {s.name for s in obj.symbols if s.name and not s.section_index}
    assert {"expm1","sinh","cosh","tanh"} <= defined and undefined == {"pcc_errno_set"}
    evaluator = CEvaluator(target_triple=target, backend="self")
    for name in ("expm1","sinh","cosh","tanh"):
        assert "define double @"+name+"(double " in text or "define external double @"+name+"(double " in text
        units = evaluator.compile_translation_units(
            [TranslationUnit(name+"_consumer.c", None,
              "#include <math.h>\ndouble consumer(double x){return "+name+"(x);}")],
            use_compile_cache=False, use_system_cpp=False, frontend_opt_level=0)
        ir = units[0][1]
        assert "call double (double) @"+name+"(double " in ir or "call double @"+name+"(double " in ir


def vectors():
    values = {0, 1, 0x8000000000000000, 0x8000000000000001,
              0x7fefffffffffffff, 0xffefffffffffffff,
              0x7ff0000000000000, 0xfff0000000000000,
              0x7ff8000000000042, 0xfff8000000000042,
              0x7ff0000000000042, 0xfff0000000000042}
    def add(x):
        values.add(struct.unpack("<Q", struct.pack("<d", x))[0])
    for e in range(1, 2047):
        raw=(e << 52) | (0 if e % 3 == 0 else 0x5555555555555 if e % 3 == 1 else 0xfffffffffffff)
        values.add(raw)
        values.add(raw | (1 << 63))
    for x in (-37.5, 37.5, -0.5, 0.5, -22.0, 22.0, -20.0, 20.0,
              -2.0**-54, 2.0**-54, -2.0**-28, 2.0**-28,
              -2.0**-27, 2.0**-27, math.ldexp(1.0,-1022), -math.ldexp(1.0,-1022),
              709.782712893384, -709.782712893384, 710.4758600739439, -710.4758600739439):
        add(x)
        add(math.nextafter(x, -math.inf))
        add(math.nextafter(x, math.inf))
    for i in range(-54,1025):
        x=(i+0.5)*math.log(2.0)
        add(x)
        add(math.nextafter(x, -math.inf))
        add(math.nextafter(x, math.inf))
    rng = random.Random(0xE101)
    for _ in range(1024):
        values.add(rng.randrange(0,1<<64))
        add(rng.uniform(-711.0, 711.0))
        add(rng.uniform(-1.0, 1.0))
    return [(raw,mode) for raw in sorted(values) for mode in (0,0x2000,0x4000,0x6000)]


REFERENCE = r"""
#include <errno.h>
#include <fenv.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <xmmintrin.h>
int main(void) {
    double (*volatile fn)(double)=log1p;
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


def _reference(tmp_path, rows, name):
    source=tmp_path/(name+"-reference.c")
    source.write_text(REFERENCE.replace("log1p", name))
    compiler=shutil.which(os.environ.get("CC","cc"))
    assert compiler is not None
    executable=tmp_path/(name+"-reference")
    built=subprocess.run([compiler,"-std=c11","-O0","-fno-builtin","-frounding-math",
                          str(source),"-lm","-o",str(executable)],capture_output=True,timeout=30)
    assert built.returncode==0,(built.stdout,built.stderr)
    encoded=b"".join(struct.pack("<QQ",*row) for row in rows)
    run=subprocess.run([str(executable)],input=encoded,capture_output=True,timeout=20)
    assert (run.returncode,run.stderr)==(0,b"")
    assert len(run.stdout)==len(rows)*24
    (tmp_path/(name+"-reference.bin")).write_bytes(run.stdout)
    return list(struct.iter_unpack("<QQQ",run.stdout))


def _startup(rows, name):
    lines=[".intel_syntax noprefix",".text",".globl _start","_start:",
           "  and rsp, -16","  sub rsp, 32","  lea r12, vectors[rip]",
           "  lea r13, vectors_end[rip]","  lea r14, observed_errno[rip]",
           "loop_begin:","  cmp r12, r13","  je loop_end",
           "  mov DWORD PTR [r14], 123",
           "  mov eax, DWORD PTR [r12 + 8]","  or eax, 8064",
           "  mov DWORD PTR [rsp + 24], eax","  ldmxcsr DWORD PTR [rsp + 24]",
           "  mov rax, QWORD PTR [r12]","  movq xmm0, rax","  call "+name,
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
def test_hyperbolic_owned_static_reference_and_stock_link(tmp_path, monkeypatch):
    rows=vectors()
    _,numeric=_numeric(tmp_path,TARGETS[0])
    # Capture each independent real provider before judging any one result;
    # a numerical failure in one must not hide the other three raw receipts.
    observations=[]
    for name in ("expm1", "sinh", "cosh", "tanh"):
        observations.append((name, _capture_owned(tmp_path, monkeypatch, rows, numeric, name)))
    for name, observation in observations:
        _check_owned(rows, name, *observation)

def _capture_owned(tmp_path, monkeypatch, rows, numeric, name):
    reference=_reference(tmp_path,rows,name)
    with monkeypatch.context() as guard:
        def forbidden(*args,**kwargs):pytest.fail("owned hyperbolic math used external compiler/linker")
        guard.setattr(subprocess,"Popen",forbidden)
        errno=_owned_c(ERRNO_SINK,"log1p_errno_sink.c")
        observer=emit_relocatable(assemble_file(_startup(rows,name)))
        image=link_static_executable([parse_relocatable(x) for x in (observer,errno,numeric)])
        stock_start=emit_relocatable(assemble_file(".intel_syntax noprefix\n.text\n.globl _start\n_start:\n call main\n mov edi,eax\n mov eax,60\n syscall\n"))
        stock_source=_stock_template().format(prefix="#include <math.h>",func=name)
        stock=_owned_c(stock_source,"stock_"+name+".c")
        stock_image=link_static_executable([parse_relocatable(x) for x in (stock_start,stock,errno,numeric)])
        (tmp_path/("stock_"+name)).write_bytes(stock_image)
        (tmp_path/("stock_"+name+".c")).write_text(stock_source)
    executable=tmp_path/(name+"-owned")
    executable.write_bytes(image);executable.chmod(0o755)
    result=subprocess.run([str(executable)],capture_output=True,timeout=20)
    (tmp_path/(name+"-owned.bin")).write_bytes(result.stdout)
    assert (result.returncode,result.stderr)==(0,b"")
    assert len(result.stdout)==len(rows)*24
    actual=list(struct.iter_unpack("<QQQ",result.stdout))
    return tmp_path,reference,actual,result.stdout


def _check_owned(rows,name,tmp_path,reference,actual,owned_bytes):
    # No correctly-rounded transcendental or exact FE_INEXACT claim.
    max_ulp=0
    for (raw,mode),(wanted,expected_errno,expected_flags),(got,errno_value,flags) in zip(rows,reference,actual):
        context=(hex(raw),hex(mode),hex(wanted),hex(got),expected_errno,errno_value,expected_flags,flags)
        assert errno_value==expected_errno,context
        assert fixed_flags(flags,wanted)==fixed_flags(expected_flags,wanted),context
        value=struct.unpack("<d",struct.pack("<Q",raw))[0]
        expected=struct.unpack("<d",struct.pack("<Q",wanted))[0]
        actual_value=struct.unpack("<d",struct.pack("<Q",got))[0]
        if math.isnan(value) or math.isinf(value) or value==0.0 or math.isinf(expected):
            assert got==wanted,context
        else:
            assert math.isfinite(actual_value),context
            assert (got>>63)==(wanted>>63),context
            diff=abs(_ordered(got)-_ordered(wanted));max_ulp=max(max_ulp,diff)
            assert diff<=8,context
    print(name.upper(),"rows",len(rows),"max ULP",max_ulp,"reference sha",hashlib.sha256((tmp_path/(name+"-reference.bin")).read_bytes()).hexdigest(),
          "owned sha",hashlib.sha256(owned_bytes).hexdigest())
