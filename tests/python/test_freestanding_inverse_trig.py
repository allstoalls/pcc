"""Owned inverse-trig binary64 ABI against independent host libm values."""
import ast
import hashlib
import math
from pathlib import Path
import platform
import random
import struct
import subprocess
import sys

import pytest

from pcc.backend.elf_x86_64 import emit_relocatable, link_static_executable, parse_relocatable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.x86_64_asm_driver import assemble_file
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from tests.owned_runtime_c_fixture import runtime_ir

ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/"pcc/runtime/py/freestanding_libc_numeric.py"
TARGETS=("x86_64-unknown-linux-gnu","aarch64-unknown-linux-gnu")
FUNCTIONS=("atan","asin","acos")


def bits(value):
    return struct.unpack("<Q",struct.pack("<d",value))[0]


def f64(raw):
    return struct.unpack("<d",struct.pack("<Q",raw))[0]


def _numeric(tmp_path,target):
    output=tmp_path/(target+".ll")
    runtime_ir(SOURCE,output,target)
    text=output.read_text()
    obj=emit_owned_object(text,target)
    return text,obj


@pytest.mark.parametrize("target",TARGETS)
def test_inverse_trig_actual_owned_provider_symbols(tmp_path,target):
    text,payload=_numeric(tmp_path,target)
    obj=parse_relocatable(payload)
    defined={s.name for s in obj.symbols if s.section_index}
    undefined={s.name for s in obj.symbols if s.name and not s.section_index}
    assert set(FUNCTIONS)<=defined
    assert set(FUNCTIONS).isdisjoint(undefined)
    assert undefined=={"pcc_errno_set"}
    for name in FUNCTIONS:
        assert "define double @"+name+"(double " in text or "define external double @"+name+"(double " in text


def _owned_c(source,name,target=TARGETS[0]):
    evaluator=CEvaluator(target_triple=target,backend="self")
    units=evaluator.compile_translation_units(
        [TranslationUnit(name,None,source)],use_compile_cache=False,
        use_system_cpp=False,frontend_opt_level=0)
    return emit_owned_object(units[0][1],target)


# Test-only observation boundary, not a math replacement; the numeric module
# owns every measured value, this sink observes its existing errno contract.
ERRNO_SINK="int observed_errno;void pcc_errno_set(int value){observed_errno=value;}"
STARTUP=r"""
.intel_syntax noprefix
.text
.globl _start
_start:
  call main
  mov r12d, eax
  test eax, eax
  je .Lexit
  mov eax, 1
  mov edi, 1
  lea rsi, pcc_math_failed[rip]
  mov edx, 32
  syscall
.Lexit:
  mov edi, r12d
  mov eax, 60
  syscall
.globl pcc_test_mxcsr_clear
pcc_test_mxcsr_clear:
  sub rsp, 8
  stmxcsr DWORD PTR [rsp]
  mov eax, DWORD PTR [rsp]
  and eax, -64
  mov DWORD PTR [rsp], eax
  ldmxcsr DWORD PTR [rsp]
  add rsp, 8
  ret
.globl pcc_test_mxcsr_flags
pcc_test_mxcsr_flags:
  sub rsp, 8
  stmxcsr DWORD PTR [rsp]
  mov eax, DWORD PTR [rsp]
  and eax, 63
  add rsp, 8
  ret
"""


def _rows():
    """Independent CPython host libm reference, not an implementation input."""
    rng=random.Random(0xA2C051)
    atan=[0.0,-0.0,math.inf,-math.inf,1.0,-1.0,2.0,-2.0,
          f64(1),f64(0x8000000000000001)]
    for _ in range(256):
        raw=rng.randrange(1<<64)
        value=f64(raw)
        if math.isfinite(value):
            atan.append(value)
    domain=[0.0,-0.0,1.0,-1.0,math.nextafter(1.0,0.0),
            math.nextafter(-1.0,0.0),f64(1),f64(0x8000000000000001)]
    domain += [rng.uniform(-1.0,1.0) for _ in range(256)]
    for offset in (1,2,3,4,7,15,31,63,127,255,1023,4095):
        domain += [f64(bits(1.0)-offset),f64(bits(-1.0)-offset)]
    rows=[]
    for index,(function,values) in enumerate(((math.atan,atan),(math.asin,domain),(math.acos,domain))):
        for value in values:
            rows.append((index,bits(value),bits(function(value))))
    return rows


def _observer():
    table=",\n".join("{%d,0x%016xULL,0x%016xULL}"%row for row in _rows())
    return r"""
#include <stdint.h>
#include <math.h>
extern int observed_errno;
void pcc_test_mxcsr_clear(void);
unsigned int pcc_test_mxcsr_flags(void);
uint64_t pcc_math_failed[4];
typedef union { uint64_t u; double f; } Bits;
static uint64_t ordered(uint64_t raw) {
    if (raw>>63) return ~raw;
    return raw | 0x8000000000000000ULL;
}
static double run(int op,double x) {
    if (op==0) return atan(x);
    if (op==1) return asin(x);
    return acos(x);
}
static const uint64_t rows[][3]={
"""+table+r"""
};
int main(void) {
    unsigned long i; Bits input,actual;
    for(i=0;i<sizeof(rows)/sizeof(rows[0]);i++) {
        uint64_t a,b,diff;
        input.u=rows[i][1]; observed_errno=123;
        actual.f=run((int)rows[i][0],input.f);
        a=ordered(actual.u); b=ordered(rows[i][2]); diff=a>b?a-b:b-a;
        if (diff>4 || observed_errno!=123 ||
            ((rows[i][2]&0x7fffffffffffffffULL)==0 && actual.u!=rows[i][2])) {
            pcc_math_failed[0]=i; pcc_math_failed[1]=input.u;
            pcc_math_failed[2]=actual.u; pcc_math_failed[3]=rows[i][2]; return 1;
        }
    }
    for(i=1;i<=2;i++) {
        input.u=0x3ff0000000000001ULL;
        observed_errno=0; pcc_test_mxcsr_clear(); actual.f=run((int)i,input.f);
        if (!isnan(actual.f) || observed_errno!=33 ||
            !(pcc_test_mxcsr_flags()&1)) return 2;
        input.u=0xfff0000000000000ULL;
        observed_errno=0; pcc_test_mxcsr_clear(); actual.f=run((int)i,input.f);
        if (!isnan(actual.f) || observed_errno!=33 ||
            !(pcc_test_mxcsr_flags()&1)) return 3;
    }
    for(i=0;i<3;i++) {
        input.u=0x7ff8000000000042ULL;
        observed_errno=123; pcc_test_mxcsr_clear(); actual.f=run((int)i,input.f);
        if (actual.u!=input.u || observed_errno!=123 ||
            (pcc_test_mxcsr_flags()&1)) return 4;
        input.u=0x7ff0000000000042ULL;
        observed_errno=123; pcc_test_mxcsr_clear(); actual.f=run((int)i,input.f);
        if (actual.u!=0x7ff8000000000042ULL || observed_errno!=123 ||
            !(pcc_test_mxcsr_flags()&1)) return 5;
    }
    return 0;
}
"""


def _stock_template():
    path=ROOT/"projects/numpy-2.4.4/vendored-meson/meson/mesonbuild/compilers/mixins/clike.py"
    raw=path.read_bytes()
    assert hashlib.sha256(raw).hexdigest()=="98edd10882878b80fc1ee2430be5d7dcac014771de2cf86e1cdfcf2d87164748"
    tree=ast.parse(raw); selected={}
    for function_name,names in (("_have_prototype_templ",("head","main")),
                                ("has_function",("stubs_fail",))):
        function=[node for node in ast.walk(tree) if isinstance(node,ast.FunctionDef)
                  and node.name==function_name][0]
        assignments={node.targets[0].id:node.value.value for node in function.body
                     if isinstance(node,ast.Assign) and len(node.targets)==1
                     and isinstance(node.targets[0],ast.Name)
                     and isinstance(node.value,ast.Constant) and isinstance(node.value.value,str)}
        for key in names:selected[key]=assignments[key]
    return selected["head"]+selected["stubs_fail"]+selected["main"]


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: sys.platform.startswith("linux") and platform.machine() in ("x86_64", "amd64"))
def test_inverse_trig_owned_static_reference_and_stock_link(tmp_path,monkeypatch):
    _,numeric=_numeric(tmp_path,TARGETS[0])
    observer=_observer()
    with monkeypatch.context() as guard:
        def forbidden(*args,**kwargs):pytest.fail("owned math consumer used external compiler/linker")
        guard.setattr(subprocess,"Popen",forbidden)
        errno=_owned_c(ERRNO_SINK,"errno_sink.c")
        control=_owned_c(observer,"inverse_trig_observer.c")
        startup=emit_relocatable(assemble_file(STARTUP))
        image=link_static_executable([parse_relocatable(x) for x in (startup,control,errno,numeric)])
        # Stock Meson links but does not execute these address probes.
        # A real, owned errno observation boundary closes the sole external.
        stock_start=emit_relocatable(assemble_file(".intel_syntax noprefix\n.text\n.globl _start\n_start:\n call main\n mov edi,eax\n mov eax,60\n syscall\n"))
        for name in FUNCTIONS:
            source=_stock_template().format(prefix="#include <math.h>",func=name)
            obj=_owned_c(source,"stock_"+name+".c")
            stock=link_static_executable([parse_relocatable(x) for x in (stock_start,obj,errno,numeric)])
            (tmp_path/("stock_"+name)).write_bytes(stock)
    executable=tmp_path/"inverse_trig_owned"
    executable.write_bytes(image);executable.chmod(0o755)
    result=subprocess.run([str(executable)],capture_output=True,timeout=10)
    (tmp_path/"observer.c").write_text(observer)
    (tmp_path/"observed.stdout.bin").write_bytes(result.stdout)
    (tmp_path/"observed.stderr.bin").write_bytes(result.stderr)
    assert (result.returncode,result.stdout,result.stderr)==(0,b"",b""), (
        "first mismatch (row,input,actual,expected)",struct.unpack("<QQQQ",result.stdout)
        if len(result.stdout)==32 else result.stdout)
