"""Linux x86-64 scalar long double interoperates with independent C objects."""
import platform
import shutil
import subprocess
import sys

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

TARGET = "x86_64-unknown-linux-gnu"

PROVIDER = """
define x86_fp80 @owned_transform(i64 %a, i64 %b, i64 %c, i64 %d, i64 %e, i64 %f, i64 %g, x86_fp80 %first, double %scale, x86_fp80 %second, i64 %h) {
entry:
  %gate = icmp eq i64 %h, 99
  br i1 %gate, label %subtract, label %direct
subtract:
  %difference = fsub x86_fp80 %first, %second
  br label %merge
direct:
  br label %merge
merge:
  %value = phi x86_fp80 [ %difference, %subtract ], [ %second, %direct ]
  ret x86_fp80 %value
}
define void @owned_copy(ptr %from, ptr %to) {
entry:
  %v = load x86_fp80, ptr %from
  store x86_fp80 %v, ptr %to
  ret void
}
"""

CONSUMER = """
declare x86_fp80 @oracle_transform(i64, i64, i64, i64, i64, i64, i64, x86_fp80, double, x86_fp80, i64)
define x86_fp80 @owned_call(x86_fp80 %left, x86_fp80 %right, i64 %gate) {
entry:
  %drop = call x86_fp80 @oracle_transform(i64 1, i64 2, i64 3, i64 4, i64 5, i64 6, i64 7, x86_fp80 %left, double 2.5, x86_fp80 %right, i64 1)
  %value = call x86_fp80 @oracle_transform(i64 1, i64 2, i64 3, i64 4, i64 5, i64 6, i64 7, x86_fp80 %left, double 2.5, x86_fp80 %right, i64 %gate)
  ret x86_fp80 %value
}
"""

PROVIDER += """
define double @owned_cast(float %v) {
entry:
  %x = fpext float %v to x86_fp80
  %y = fadd x86_fp80 %x, 0xK3FC08000000000000000
  %z = fptrunc x86_fp80 %y to double
  ret double %z
}
define x86_fp80 @owned_uint(i64 %in) {
entry:
  %v = uitofp i64 %in to x86_fp80
  ret x86_fp80 %v
}
define x86_fp80 @owned_sint(i8 %in) {
entry:
  %v = sitofp i8 %in to x86_fp80
  %r = fneg x86_fp80 %v
  ret x86_fp80 %r
}
define i32 @owned_compare(x86_fp80 %left, x86_fp80 %right) {
entry:
  %less = fcmp olt x86_fp80 %left, %right
  %unordered = fcmp uno x86_fp80 %left, %right
  %l = zext i1 %less to i32
  %u = zext i1 %unordered to i32
  %shifted = shl i32 %u, 1
  %bits = or i32 %l, %shifted
  ret i32 %bits
}
"""

FRONTEND_SOURCE = """
long double c_scalar(long double x, long double y) { return x - y; }
int c_to_int(long double x) { return (int)x; }
long long c_to_i64(long double x) { return (long long)x; }
unsigned c_to_u32(long double x) { return (unsigned)x; }
unsigned long long c_to_u64(long double x) { return (unsigned long long)x; }
"""

ORACLE = """#include <string.h>
#include <stdio.h>
#include <math.h>
#include <fenv.h>
typedef unsigned long long u64;
extern long double owned_transform(u64,u64,u64,u64,u64,u64,u64,long double,double,long double,u64);
extern long double owned_call(long double,long double,u64);
extern double owned_cast(float);
extern long double owned_uint(unsigned long long);
extern long double owned_sint(signed char);
extern int owned_compare(long double,long double);
extern long double c_scalar(long double,long double);
extern int c_to_int(long double);
extern long long c_to_i64(long double);
extern unsigned c_to_u32(long double);
extern unsigned long long c_to_u64(long double);
extern void owned_copy(const void *, void *);
long double oracle_transform(u64 a,u64 b,u64 c,u64 d,u64 e,u64 f,u64 g,long double x,double scale,long double y,u64 h) {
  if(a!=1||b!=2||c!=3||d!=4||e!=5||f!=6||g!=7||scale!=2.5) return 9876.0L;
  return h==99 ? x-y : y;
}
int main(void) {
  long double x=1.0L+0x1p-63L;
  long double y=-0.0L;
  for(int j=0;j<64;j++){
    if(owned_transform(1,2,3,4,5,6,7,x,2.5,1.0L,99)!=0x1p-63L)return 1;
    if(!signbit(owned_transform(1,2,3,4,5,6,7,x,2.5,y,0)))return 2;
    if(owned_call(x,1.0L,99)!=0x1p-63L)return 3;
    if(!signbit(owned_call(x,y,0)))return 4;
  }
  const unsigned char payload[10]={0x42,0,0,0,0,0,0,0x80,0xff,0x7f};
  unsigned char sink[16];
  memset(sink,0xAA,16);
  owned_copy(payload,sink);
  if (memcmp(payload,sink,10)!=0) return 5;
  for(int j=10;j<16;j++)if(sink[j]!=0xAA)return 6;
  if (owned_cast(1.25f) != 1.25) return 7;
  if (owned_compare(x,1.0L) != 0 || owned_compare(1.0L,x) != 1) return 8;
  if (owned_compare(NAN,1.0L) != 2 || owned_compare(1.0L,NAN) != 2) return 9;
  if (c_scalar(x,1.0L) != 0x1p-63L) return 10;
  if (owned_uint(~0ULL) != 18446744073709551615.0L) return 11;
  if (owned_uint(15) != 15.0L || owned_sint(-71) != 71.0L) return 12;
  /* Conversions truncate toward zero whatever the rounding mode is, and the
     unsigned path must be exact on both sides of 2**63. */
  const int modes[] = {FE_TONEAREST, FE_DOWNWARD, FE_UPWARD, FE_TOWARDZERO};
  for (int m=0;m<4;m++) {
    if (fesetround(modes[m])) return 13;
    if (c_to_int(-2.75L) != -2 || c_to_int(2.75L) != 2) return 14;
    if (c_to_i64(-0x1p63L) != (-9223372036854775807LL-1) ||
        c_to_i64(9223372036854775806.5L) != 9223372036854775806LL) return 15;
    if (c_to_u32(4294967295.75L) != 4294967295u || c_to_u32(0.99L) != 0) return 16;
    if (c_to_u64(9223372036854775807.0L) != 9223372036854775807ULL ||
        c_to_u64(0x1p63L) != 0x8000000000000000ULL ||
        c_to_u64(18446744073709551615.0L) != ~0ULL || c_to_u64(1.5L) != 1) return 17;
    if (fegetround() != modes[m]) return 18;
  }
  puts("both cross-compiler call directions, stack alignment, x87 precision, signed zero, 10-byte copy and unused-return cleanup pass");
}
"""

@pytest.mark.parametrize("opt_level", [0, 2])
def test_linux_fp80_mixed_c_abi(tmp_path, opt_level):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        pytest.skip("requires Linux x86-64 execution")
    gcc = shutil.which("gcc")
    if gcc is None:
        pytest.skip("requires an independent GCC ABI oracle")

    units = CEvaluator(target_triple=TARGET, backend="self").compile_translation_units(
        [TranslationUnit("scalar.c", None, FRONTEND_SOURCE)],
        use_system_cpp=False, use_compile_cache=False, frontend_opt_level=opt_level,
    )
    object_files = []
    for filename, ir in (
        ("provider", f'target triple = "{TARGET}"\n' + PROVIDER),
        ("consumer", f'target triple = "{TARGET}"\n' + CONSUMER),
        ("source", units[0][1]),
    ):
        obj = tmp_path / (filename + ".o")
        obj.write_bytes(emit_owned_object(ir, TARGET))
        object_files.append(obj)
    oracle = tmp_path / "oracle.c"
    oracle.write_text(ORACLE)
    harness = tmp_path / "harness"
    subprocess.run([gcc, "-O2", "-frounding-math", oracle, *object_files, "-lm", "-o", harness], check=True)
    subprocess.run([harness], check=True)
