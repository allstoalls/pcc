"""Verify the SysV C complex x87 identity through source, text and indexed IR."""
import platform
import shutil
import subprocess
import sys

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.self_backend_indexed_codec import decode_indexed_module_file, encode_indexed_module_file
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.self_backend_x86_64_linux import _emit_x86_64_module
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

TARGET = "x86_64-unknown-linux-gnu"
SOURCES = (
    "long double _Complex owned_relay(long double _Complex z) { return z; }",
    """
typedef long double _Complex complex_long_double;
complex_long_double owned_from_parts(long double real, long double imag) {
  return real + imag * (complex_long_double)__builtin_complex(0.0f, 1.0f);
}
""",
    """
extern long double _Complex oracle_relay(long double _Complex);
long double _Complex owned_call_oracle(long double _Complex z) {
  oracle_relay(z);
  return oracle_relay(z);
}
""",
    """
#include <complex.h>
long double _Complex owned_swap(long double _Complex v) {
  union {long double _Complex z; long double p[2];} u;
  u.z=v; return CMPLXL(u.p[1],u.p[0]);
}
""",
)
ORACLE = """#include <complex.h>
#include <math.h>
#include <stdio.h>
typedef long double _Complex CPL;
CPL owned_relay(CPL);
CPL owned_call_oracle(CPL);
CPL owned_swap(CPL);
CPL owned_from_parts(long double, long double);
CPL oracle_relay(CPL z) { return CMPLXL(cimagl(z),creall(z)); }
int main(void) {
  const long double x=1.0L+0x1p-63L;
  const CPL z=CMPLXL(x,-0.0L);
  const CPL from_parts=owned_from_parts(x,-0x1p3200L);
  if (creall(from_parts)!=x || cimagl(from_parts)!=-0x1p3200L) return 4;
  for (int k=0;k<64;k++) {
    CPL a=owned_relay(z), b=owned_call_oracle(z), c=owned_swap(z);
    if (creall(a)!=x || !signbit(cimagl(a))) return 1;
    if (cimagl(b)!=x || !signbit(creall(b))) return 2;
    if (cimagl(c)!=x || !signbit(creall(c))) return 3;
  }
  puts("GCC to PCC and PCC to GCC pass complex x87 registers and signed zero");
}
"""

@pytest.mark.parametrize("opt_level", [0, 2])
def test_complex_extended_sysv_gcc_interop_with_indexed_roundtrip(tmp_path, opt_level):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        pytest.skip("requires Linux x86-64 execution")
    gcc = shutil.which("gcc")
    if gcc is None:
        pytest.skip("requires independent GCC ABI oracle")
    evaluator = CEvaluator(target_triple=TARGET, backend="self")
    objects = []
    for i, source in enumerate(SOURCES):
        text = evaluator.compile_translation_units(
            [TranslationUnit(f"owned-{i}.c", None, source)],
            use_system_cpp=False, use_compile_cache=False, frontend_opt_level=opt_level,
        )[0][1]
        module = parse_self_backend_module(text)
        assert any(f.ret_type.is_sysv_complex_x87 for f in module.functions)
        sidecar = tmp_path / f"owned-{i}.pidx"
        encode_indexed_module_file(str(sidecar), module)
        decoded = decode_indexed_module_file(str(sidecar))
        assert any(f.ret_type.is_sysv_complex_x87 for f in decoded.functions)
        assert _emit_x86_64_module("", module=decoded) == _emit_x86_64_module(text)
        obj = tmp_path / f"owned-{i}.o"
        obj.write_bytes(emit_owned_object(text, TARGET))
        objects.append(obj)
    reference = tmp_path / "reference.c"
    reference.write_text(ORACLE)
    executable = tmp_path / "mixed"
    subprocess.run([gcc, "-O2", reference, *objects, "-o", executable], check=True)
    subprocess.run([executable], check=True)
