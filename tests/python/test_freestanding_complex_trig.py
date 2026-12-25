"""Actual owned six double-complex transcendental providers, independent C99 libm."""
import hashlib
import math
from pathlib import Path
import os
import platform
import random
import shutil
import struct
import subprocess
import sys

import pytest

from pcc.backend.elf_x86_64 import emit_relocatable, link_static_executable, parse_relocatable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.x86_64_asm_driver import assemble_file
from tests.python.math_flags import fixed_flags
from tests.owned_runtime_c_fixture import runtime_ir
from tests.python.test_freestanding_inverse_trig import TARGETS,_numeric,_owned_c,_stock_template

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/"pcc/runtime/py/freestanding_linux_complex.py"
FUNCTIONS=("csinh","ccosh","csin","ccos","ctanh","ctan")
PRIVATE_SERVICES={"pcc_numeric_complex_hyperbolic_into","pcc_numeric_complex_tanh_into"}
COMPLEX_DEPS=PRIVATE_SERVICES|{"pcc_errno_get","pcc_errno_set"}
ERRNO_SINK="int observed_errno;int pcc_errno_get(void){return observed_errno;}void pcc_errno_set(int x){observed_errno=x;}"


def _complex(tmp_path,target):
    out=tmp_path/("complex-"+target+".ll")
    runtime_ir(SOURCE,out,target)
    text=out.read_text()
    return text,emit_owned_object(text,target)


@pytest.mark.parametrize("target",TARGETS)
def test_complex_trig_owned_provider_and_direct_call_abi(tmp_path,target):
    text,payload=_complex(tmp_path,target)
    obj=parse_relocatable(payload)
    defined={s.name for s in obj.symbols if s.section_index}
    undefined={s.name for s in obj.symbols if s.name and not s.section_index}
    assert set(FUNCTIONS)|{"creal","cimag","conj"}<=defined
    assert {name+"f" for name in FUNCTIONS+("creal","cimag","conj")}<=defined
    assert undefined==COMPLEX_DEPS
    numeric_text,numeric_payload=_numeric(tmp_path,target)
    numeric_obj=parse_relocatable(numeric_payload)
    assert PRIVATE_SERVICES<={s.name for s in numeric_obj.symbols if s.section_index}
    assert {s.name for s in numeric_obj.symbols if s.name and not s.section_index}=={"pcc_errno_set"}
    assert "define external void @pcc_numeric_complex_hyperbolic_into(double " in numeric_text
    assert "define external void @pcc_numeric_complex_tanh_into(double " in numeric_text
    for name in FUNCTIONS:
        assert "define external { double, double } @"+name+"({ double, double } " in text
        assert "define external { float, float } @"+name+"f({ float, float } " in text
    src="#include <complex.h>\n"+"\n".join(
        "double complex call_"+name+"(double complex z){return "+name+"(z);}"
        for name in FUNCTIONS)
    caller=parse_relocatable(_owned_c(src,"complex-trig-caller.c",target))
    assert {s.name for s in caller.symbols if s.name and not s.section_index}==set(FUNCTIONS)
    assert {"call_"+name for name in FUNCTIONS}<={s.name for s in caller.symbols if s.section_index}


@pytest.mark.parametrize("symbol,signature,result,body",[
    ("sin","(c_double,)","c_double","return forbidden(x)"),
    ("pcc_numeric_complex_hyperbolic_into","(c_double,c_double,c_int32,c_ptr)","c_void",
     "out=stack_alloc(16)\n    forbidden(x,x,0,out)\n    return load_f64(out,0)"),
    ("pcc_numeric_complex_tanh_into","(c_double,c_double,c_ptr)","c_double",
     "out=stack_alloc(16)\n    return forbidden(x,x,out)"),
])
def test_complex_private_freestanding_boundary_rejects_wrong_or_arbitrary_calls(tmp_path,symbol,signature,result,body):
    from pcc.frontends.python.pipeline_freestanding import freestanding_allowed_external_symbols
    from pcc.frontends.python.pipeline_modes import PyPipelineError
    source=("""
from pcc.extern import c_abi_export,extern,c_double,c_int32,c_int64,c_ptr,c_void
from pcc.unsafe import stack_alloc,load_f64
__pcc_freestanding__ = True
forbidden=extern(%r,%s,%s)
@c_abi_export("complex_wrong_signature_probe")
def probe(x:float)->float:
    %s
"""%(symbol,signature,result,body))
    assert symbol not in freestanding_allowed_external_symbols(source)
    path=tmp_path/"complex_wrong.py";path.write_text(source)
    with pytest.raises(PyPipelineError,match="outside its verified closure"):
        runtime_ir(path,tmp_path/"wrong.ll",TARGETS[0])


def _raw(x):
    return struct.unpack("<Q",struct.pack("<d",x))[0]


def _float(x):
    return struct.unpack("<d",struct.pack("<Q",x))[0]


def vectors():
    raw={0,1,2,0x000fffffffffffff,0x0010000000000000,0x0010000000000001,
         0x3ff0000000000000,0x7fefffffffffffff,0x7ff0000000000000,
         0x7ff8000000000042,0x7ff0000000000042}
    raw|={x | (1<<63) for x in raw}
    for x in (0.25,0.5,math.pi/2,math.pi,20.0,22.0,350.0,700.0,710.4758600739439,
              745.0,1400.0,1456.0):
        raw.add(_raw(x));raw.add(_raw(-x))
    pairs={(a,b) for a in raw for b in raw}
    rng=random.Random(0xC99)
    for _ in range(1024):
        pairs.add((rng.randrange(1<<64),rng.randrange(1<<64)))
        pairs.add((_raw(rng.uniform(-745.0,745.0)),_raw(rng.uniform(-745.0,745.0))))
    for i in range(1,57):
        tiny=math.ldexp(1.0,-i)
        for a in (tiny,-tiny):
            for b in (math.pi/2,math.nextafter(math.pi/2,0.0),math.nextafter(math.pi/2,math.inf)):
                pairs.add((_raw(a),_raw(b)));pairs.add((_raw(b),_raw(a)))
    return [(a,b,mode) for a,b in sorted(pairs) for mode in (0,0x2000,0x4000,0x6000)]


REFERENCE=r"""
#include <complex.h>
#include <errno.h>
#include <fenv.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <xmmintrin.h>
int main(void) {
    double complex (*volatile fn)(double complex)=FUNCTION;
    uint64_t row[3],result[4];
    const int modes[]={FE_TONEAREST,FE_DOWNWARD,FE_UPWARD,FE_TOWARDZERO};
    while(fread(row,sizeof(row),1,stdin)==1) {
        double complex x,y;
        memcpy(&x,row,sizeof(x));
        if(fesetround(modes[(row[2]>>13)&3]) || feclearexcept(FE_ALL_EXCEPT)) return 1;
        _mm_setcsr(0x1f80|(unsigned)row[2]);
        errno=123;
        y=fn(x);memcpy(result,&y,sizeof(y));
        result[2]=errno;result[3]=_mm_getcsr()&63;
        if(fwrite(result,sizeof(result),1,stdout)!=1)return 2;
    }
    return ferror(stdin)?3:0;
}
"""


def _reference(tmp_path,rows,name):
    source=tmp_path/(name+"-reference.c");source.write_text(REFERENCE.replace("FUNCTION",name))
    cc=shutil.which(os.environ.get("CC","cc"));assert cc
    exe=tmp_path/(name+"-reference")
    built=subprocess.run([cc,"-std=c17","-O0","-fno-builtin","-frounding-math",str(source),"-lm","-o",str(exe)],
                         capture_output=True,timeout=30)
    assert built.returncode==0,(built.stdout,built.stderr)
    encoded=b"".join(struct.pack("<QQQ",*row) for row in rows)
    run=subprocess.run([str(exe)],input=encoded,capture_output=True,timeout=20)
    assert (run.returncode,run.stderr)==(0,b"")
    assert len(run.stdout)==len(rows)*32
    (tmp_path/(name+"-reference.bin")).write_bytes(run.stdout)
    return list(struct.iter_unpack("<QQQQ",run.stdout))


def _startup(rows,name):
    lines=[".intel_syntax noprefix",".text",".globl _start","_start:",
           " and rsp,-16"," sub rsp,48"," lea r12,vectors[rip]",
           " lea r13,vectors_end[rip]"," lea r14,observed_errno[rip]",
           "loop_begin:"," cmp r12,r13"," je loop_end",
           " mov DWORD PTR [r14],123"," mov eax,DWORD PTR [r12+16]"," or eax,8064",
           " mov DWORD PTR [rsp+32],eax"," ldmxcsr DWORD PTR [rsp+32]",
           " mov rax,QWORD PTR [r12]"," movq xmm0,rax"," mov rax,QWORD PTR [r12+8]",
           " movq xmm1,rax"," call "+name," movsd QWORD PTR [rsp],xmm0"," movsd QWORD PTR [rsp+8],xmm1",
           " mov eax,DWORD PTR [r14]"," mov QWORD PTR [rsp+16],rax"," stmxcsr DWORD PTR [rsp+32]",
           " mov eax,DWORD PTR [rsp+32]"," and eax,63"," mov QWORD PTR [rsp+24],rax",
           " mov eax,1"," mov edi,1"," mov rsi,rsp"," mov edx,32"," syscall",
           " add r12,24"," jmp loop_begin","loop_end:"," mov eax,60"," xor edi,edi"," syscall",
           ".section .rodata","vectors:"]
    for a,b,mode in rows:
        lines += [" .quad "+str(a)," .quad "+str(b)," .quad "+str(mode)]
    lines.append("vectors_end:")
    return "\n".join(lines)+"\n"


def _ordered(raw):
    return (~raw & ((1<<64)-1)) if raw>>63 else raw | (1<<63)


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda:sys.platform.startswith("linux") and platform.machine() in ("x86_64","amd64"))
def test_complex_trig_native_reference_and_all_stock_links(tmp_path,monkeypatch):
    rows=vectors()
    _,numeric=_numeric(tmp_path,TARGETS[0])
    _,complex_object=_complex(tmp_path,TARGETS[0])
    observations=[]
    for name in FUNCTIONS:
        reference=_reference(tmp_path,rows,name)
        with monkeypatch.context() as strict:
            def forbidden(*args,**kwargs):pytest.fail("owned complex math invoked host tools")
            strict.setattr(subprocess,"Popen",forbidden)
            errno=_owned_c(ERRNO_SINK,"complex_errno_sink.c")
            observer=emit_relocatable(assemble_file(_startup(rows,name)))
            image=link_static_executable([parse_relocatable(x) for x in (observer,errno,complex_object,numeric)])
            start=emit_relocatable(assemble_file(".intel_syntax noprefix\n.text\n.globl _start\n_start:\n call main\n mov edi,eax\n mov eax,60\n syscall\n"))
            stock=_stock_template().format(prefix="#include <complex.h>",func=name)
            stock_object=_owned_c(stock,"stock_"+name+".c")
            stock_image=link_static_executable([parse_relocatable(x) for x in (start,stock_object,errno,complex_object,numeric)])
            (tmp_path/("stock_"+name)).write_bytes(stock_image)
            (tmp_path/("stock_"+name+".c")).write_text(stock)
        exe=tmp_path/(name+"-owned");exe.write_bytes(image);exe.chmod(0o755)
        run=subprocess.run([str(exe)],capture_output=True,timeout=20)
        assert (run.returncode,run.stderr)==(0,b"")
        assert len(run.stdout)==len(rows)*32
        (tmp_path/(name+"-owned.bin")).write_bytes(run.stdout)
        observations.append((name,reference,list(struct.iter_unpack("<QQQQ",run.stdout))))
    # Every actual function's raw independent reference and owned receipts
    # survive even when the first numerical comparison fails.
    for name,reference,actual in observations:
        maximum=0
        for (a,b,mode),(wr,wi,er,ef),(gr,gi,ar,af) in zip(rows,reference,actual):
            context=(name,hex(a),hex(b),hex(mode),hex(wr),hex(wi),hex(gr),hex(gi),er,ar,ef,af)
            assert er==ar and fixed_flags(ef,wr,wi)==fixed_flags(af,wr,wi),context
            for wanted,got in ((wr,gr),(wi,gi)):
                if math.isnan(_float(wanted)):
                    assert math.isnan(_float(got)) and got&0x8000000000000,context
                elif math.isinf(_float(wanted)):
                    assert got==wanted,context
                else:
                    assert math.isfinite(_float(got)) and got>>63==wanted>>63,context
                    ulp=abs(_ordered(got)-_ordered(wanted));maximum=max(maximum,ulp)
                    assert ulp<=32,context
        print(name.upper(),"rows",len(rows),"max ULP",maximum,
              "reference SHA",hashlib.sha256((tmp_path/(name+"-reference.bin")).read_bytes()).hexdigest(),
              "owned SHA",hashlib.sha256((tmp_path/(name+"-owned.bin")).read_bytes()).hexdigest())
