"""Double-complex ABI against pcc's freestanding complex provider on Linux."""
from pathlib import Path
import platform
import shutil
import subprocess
import sys

import pytest

from pcc.backend.elf_x86_64 import emit_relocatable, link_static_executable, parse_relocatable
from pcc.backend.x86_64_asm_driver import assemble_file
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from tests.python.test_freestanding_inverse_trig import TARGETS, _numeric, _owned_c, _stock_template
from tests.python.test_freestanding_complex_trig import COMPLEX_DEPS, PRIVATE_SERVICES, ERRNO_SINK
from tests.owned_runtime_c_fixture import runtime_ir
from pcc.backend.owned_object_emit import emit_owned_object

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT/"pcc/runtime/py/freestanding_linux_complex.py"

CALLER = """#include <complex.h>
double pcc_observe_real(double complex z) {
    double complex w=conj(z); return creal(w);
}
double pcc_observe_imag(double complex z) {
    double complex w=conj(z); return cimag(w);
}
double complex pcc_observe_identity(double complex z) {
    double complex w=conj(z); w=conj(w); return w;
}
double complex pcc_observe_conj(double complex z) {return conj(z);}
"""

HOST_BRIDGE = """#include <complex.h>
extern double complex host_identity(double complex z);
double complex pcc_roundtrip_host(double complex z) {return host_identity(z);}
"""


def _provider(tmp_path,target):
    out=tmp_path/(target+".ll")
    runtime_ir(SOURCE,out,target)
    text=out.read_text()
    payload=emit_owned_object(text,target)
    return text,payload


@pytest.mark.parametrize("target",TARGETS)
def test_direct_double_complex_actual_provider_and_c_caller(tmp_path,target):
    text,provider=_provider(tmp_path,target)
    obj=parse_relocatable(provider)
    defined={s.name for s in obj.symbols if s.section_index}
    undefined={s.name for s in obj.symbols if s.name and not s.section_index}
    assert {"creal","cimag","conj"}<=defined and undefined == COMPLEX_DEPS
    # The same complete original provider now owns the six complex trig
    # functions; retain exact private dependency accounting on both targets.
    _, numeric = _numeric(tmp_path, target)
    numeric_obj = parse_relocatable(numeric)
    assert PRIVATE_SERVICES <= {s.name for s in numeric_obj.symbols if s.section_index}
    assert {s.name for s in numeric_obj.symbols if s.name and not s.section_index} == {"pcc_errno_set"}
    assert "{ double, double }" in text
    payload=_owned_c(CALLER,"component-caller.c",target)
    obj=parse_relocatable(payload)
    defined={s.name for s in obj.symbols if s.section_index}
    undefined={s.name for s in obj.symbols if s.name and not s.section_index}
    assert {"pcc_observe_real","pcc_observe_imag","pcc_observe_identity","pcc_observe_conj"}<=defined
    assert undefined=={"creal","cimag","conj"}


@pytest.mark.parametrize("source",[
    "double _Complex f(double _Complex z){return unknown(z);}",
    "double _Complex f(double _Complex z){if(0){return z*z;}return z;}",
])
def test_direct_complex_unsupported_semantics_remain_fail_closed(source, tmp_path):
    evaluator=CEvaluator(target_triple=TARGETS[0],backend="self")
    with pytest.raises(CodegenError,match="C complex types are not implemented"):
        evaluator.compile_translation_units([TranslationUnit("unsupported.c",None,source)],
            use_compile_cache=False,use_system_cpp=False,frontend_opt_level=2)


@pytest.mark.parametrize("target",("x86_64-w64-windows-gnu","x86_64-pc-windows-msvc"))
def test_not_yet_qualified_complex_abi_target_rejected(target):
    evaluator=CEvaluator(target_triple=target,backend="self")
    with pytest.raises(CodegenError,match="C complex types are not implemented"):
        evaluator.compile_translation_units([TranslationUnit("unsupported.c",None,
            "double _Complex f(double _Complex z){return z;}")],
            use_compile_cache=False,use_system_cpp=False,frontend_opt_level=2)


HOST_REFERENCE = r"""
#include <complex.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
extern double pcc_observe_real(double complex z);
extern double pcc_observe_imag(double complex z);
extern double complex pcc_observe_conj(double complex z);
extern double complex pcc_observe_identity(double complex z);
extern double complex pcc_roundtrip_host(double complex z);
double complex host_identity(double complex z) {return z;}
static uint64_t raw(double x) {uint64_t bits;memcpy(&bits,&x,8);return bits;}
int main(void) {
    uint64_t rows[] = {0,1,UINT64_C(0x8000000000000000),UINT64_C(0x8000000000000001),
        UINT64_C(0x3ff0000000000000),UINT64_C(0xbff0000000000000),
        UINT64_C(0x7fefffffffffffff),UINT64_C(0x7ff0000000000000),
        UINT64_C(0xfff0000000000000),UINT64_C(0x7ff8000000000042),
        UINT64_C(0x7ff0000000000042)};
    for(unsigned i=0;i<sizeof(rows)/sizeof(rows[0]);++i)
        for(unsigned j=0;j<sizeof(rows)/sizeof(rows[0]);++j) {
            uint64_t bits[2]={rows[i],rows[j]},out[2];
            double complex z,w;
            memcpy(&z,bits,sizeof(z));
            if(raw(pcc_observe_real(z))!=bits[0])return 1;
            if(raw(pcc_observe_imag(z))!=(bits[1]^UINT64_C(0x8000000000000000)))return 2;
            w=pcc_observe_conj(z); memcpy(out,&w,sizeof(w));
            if(out[0]!=bits[0]||out[1]!=(bits[1]^UINT64_C(0x8000000000000000)))return 3;
            w=pcc_observe_identity(z); memcpy(out,&w,sizeof(w));
            if(out[0]!=bits[0]||out[1]!=bits[1])return 4;
            w=pcc_roundtrip_host(z); memcpy(out,&w,sizeof(w));
            if(out[0]!=bits[0]||out[1]!=bits[1])return 5;
        }
    puts("COMPLEX_ABI_121_PASS");return 0;
}
"""


STARTUP = """.intel_syntax noprefix
.text
.globl _start
_start:
 and rsp, -16
 mov rax, 0x4008000000000000
 movq xmm0,rax
 mov rax, 0xc010000000000000
 movq xmm1,rax
 call pcc_observe_conj
 movq rax,xmm0
 mov rdx,0x4008000000000000
 cmp rax,rdx
 jne wrong
 movq rax,xmm1
 mov rdx,0x4010000000000000
 cmp rax,rdx
 jne wrong
 xor edi,edi
 jmp exit
wrong:
 mov edi,1
exit:
 mov eax,60
 syscall
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda:sys.platform.startswith("linux") and platform.machine() in ("x86_64","amd64"))
def test_direct_complex_bidirectional_independent_native_and_stock_link(tmp_path,monkeypatch):
    _,provider=_provider(tmp_path,TARGETS[0])
    _,numeric=_numeric(tmp_path,TARGETS[0])
    with monkeypatch.context() as strict:
        def forbidden(*args,**kwargs):pytest.fail("owned complex route used host tools")
        strict.setattr(subprocess,"Popen",forbidden)
        caller=_owned_c(CALLER,"component-caller.c")
        bridge=_owned_c(HOST_BRIDGE,"host-bridge.c")
        # Existing test-only errno observer; all numerical code is the real
        # owned freestanding numeric sibling, never a stub or system libm.
        errno=_owned_c(ERRNO_SINK,"component-errno-observer.c")
        startup=emit_relocatable(assemble_file(STARTUP))
        image=link_static_executable([parse_relocatable(x) for x in (startup,caller,provider,numeric,errno)])
        for func in ("creal","cimag","conj"):
            source=_stock_template().format(prefix="#include <complex.h>",func=func)
            stock=_owned_c(source,"stock_"+func+".c")
            stock_start=emit_relocatable(assemble_file(".intel_syntax noprefix\n.text\n.globl _start\n_start:\n call main\n mov edi,eax\n mov eax,60\n syscall\n"))
            stock_image=link_static_executable([parse_relocatable(x) for x in (stock_start,stock,provider,numeric,errno)])
            (tmp_path/("stock_"+func)).write_bytes(stock_image)
    static=tmp_path/"owned-complex"
    static.write_bytes(image);static.chmod(0o755)
    result=subprocess.run([str(static)],capture_output=True,timeout=20)
    assert (result.returncode,result.stdout,result.stderr)==(0,b"",b"")
    # Separate independent GCC reference caller/callee cross-link only;
    # neither the owned static output nor Meson proof used the host compiler.
    cc=shutil.which("gcc")
    assert cc is not None
    for name,payload in (("provider.o",provider),("caller.o",caller),("bridge.o",bridge),
                         ("numeric.o",numeric),("errno.o",errno)):
        (tmp_path/name).write_bytes(payload)
    source=tmp_path/"reference.c";source.write_text(HOST_REFERENCE)
    exe=tmp_path/"reference"
    built=subprocess.run([cc,"-std=c17","-pedantic-errors","-fno-builtin","-O0",str(source),
        str(tmp_path/"provider.o"),str(tmp_path/"caller.o"),str(tmp_path/"bridge.o"),
        str(tmp_path/"numeric.o"),str(tmp_path/"errno.o"),"-o",str(exe)],
        capture_output=True,timeout=30)
    assert built.returncode==0,(built.stdout,built.stderr)
    result=subprocess.run([str(exe)],capture_output=True,timeout=20)
    assert (result.returncode,result.stdout,result.stderr)==(0,b"COMPLEX_ABI_121_PASS\n",b"")


@pytest.mark.parametrize("target", TARGETS)
def test_unused_complex_typedef_chain_preserves_ordinary_c_execution_shape(tmp_path, target):
    source = """#include <complex.h>
    typedef double _Complex npy_cdouble;
    typedef float _Complex npy_cfloat;
    typedef long double _Complex npy_clongdouble;
    typedef npy_cdouble npy_complex128;
    typedef npy_cfloat npy_complex64;
    typedef npy_clongdouble npy_complex256;
    int ordinary(void) { return 42; }
    """
    payload = _owned_c(source, "unused-complex-typedef.c", target)
    obj = parse_relocatable(payload)
    names = {s.name for s in obj.symbols if s.name and s.section_index}
    assert "ordinary" in names
    # The original typedefs do not emit externally addressable objects.
    assert not any(name.startswith("npy_c") for name in names)


@pytest.mark.parametrize("source", [
    "typedef float _Complex C; C value;",
    "typedef long double _Complex C; typedef C A; A *p;",
    "typedef double _Complex C; C f(C z){return z;}",
    "typedef float _Complex C; int f(void){return sizeof(C);}",
    "typedef float _Complex C; int f(void){if(0){C z;}return 2;}",
    "typedef double _Complex C; struct S { C z; };",
    "int f(void){typedef float _Complex C;return 1;}",
])
def test_complex_typedef_values_need_a_qualified_target(source):
    def compile_for(target):
        return CEvaluator(target_triple=target, backend="self").compile_translation_units(
            [TranslationUnit("typedef-value.c",None,source)],
            use_compile_cache=False,use_system_cpp=False,frontend_opt_level=2)
    assert emit_owned_object(compile_for(TARGETS[0])[0][1], TARGETS[0])
    with pytest.raises(CodegenError, match="C complex types are not implemented for target"):
        compile_for("x86_64-pc-windows-msvc")


@pytest.mark.parametrize("target", TARGETS)
def test_linux_float_complex_components_are_prototyped_and_owned(tmp_path, target):
    _, provider = _provider(tmp_path, target)
    obj = parse_relocatable(provider)
    defined = {symbol.name for symbol in obj.symbols if symbol.section_index}
    assert {"crealf", "cimagf"} <= defined
    payload = _owned_c("""#include <complex.h>
float observe_real(float complex z) {return crealf(z);}
float observe_imag(float complex z) {return cimagf(z);}
""", "float-component-caller.c", target)
    caller = parse_relocatable(payload)
    assert {s.name for s in caller.symbols if s.name and not s.section_index} == {
        "crealf", "cimagf",
    }


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: sys.platform.startswith("linux") and platform.machine() in ("x86_64", "amd64"))
def test_linux_float_complex_component_bits_against_gcc(tmp_path):
    target = TARGETS[0]
    _, provider = _provider(tmp_path, target)
    _, numeric = _numeric(tmp_path, target)
    errno = _owned_c(ERRNO_SINK, "component-errno-observer.c")
    for name, blob in (("provider.o", provider), ("numeric.o", numeric), ("errno.o", errno)):
        (tmp_path / name).write_bytes(blob)
    c = tmp_path / "float-oracle.c"
    c.write_text(r"""
#include <complex.h>
#include <stdint.h>
#include <string.h>
static float from_bits(uint32_t x) { float f; memcpy(&f, &x, 4); return f; }
static uint32_t bits(float f) { uint32_t x; memcpy(&x, &f, 4); return x; }
int main(void) {
    const uint32_t values[] = {0, 0x80000000u, 1, 0x807fffffu, 0x3f800000u,
                              0x7f800000u, 0x7fc12345u};
    for (unsigned r = 0; r < 7; ++r) {
        for (unsigned i = 0; i < 7; ++i) {
            float complex z = CMPLXF(from_bits(values[r]), from_bits(values[i]));
            if (bits(crealf(z)) != values[r] || bits(cimagf(z)) != values[i]) return 1;
        }
    }
    return 0;
}
""")
    gcc = shutil.which("gcc")
    assert gcc is not None
    exe = tmp_path / "float-oracle"
    subprocess.run([gcc, "-std=c17", "-pedantic-errors", "-O0", "-fno-builtin",
                    str(c), str(tmp_path / "provider.o"), str(tmp_path / "numeric.o"),
                    str(tmp_path / "errno.o"), "-o", str(exe)],
                   capture_output=True, timeout=30, check=True)
    subprocess.run([str(exe)], capture_output=True, timeout=20, check=True)
