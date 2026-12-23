"""C++ x87 records use sret, not the C complex return convention, and constants keep 64 bits of precision."""
import shutil
import subprocess

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

TARGET = "x86_64-unknown-linux-gnu"
SOURCE = r"""
struct Pair {long double value[2];};
extern "C" Pair oracle_pair(Pair);
extern "C" Pair owned_pair(Pair a) { Pair out; out.value[0]=a.value[1]; out.value[1]=a.value[0]; return out; }
extern "C" Pair owned_pair_call(Pair a) { return oracle_pair(a); }
extern "C" long double owned_pair_first(Pair a) { return a.value[0]; }
struct Many {long double value[3]; int tag;};
struct Mixed {int tag; long double value; double tail[5];};
extern "C" Many oracle_many(Many, int, Mixed);
extern "C" Many owned_many(Many a, int n, Mixed b) {
  Many out = a, kept[2]; kept[1] = out; out = kept[1];
  out.value[1] = a.value[0] * n + b.value; out.tag += b.tag + (int)b.tail[4]; return out;
}
extern "C" Many owned_many_call(Many a, int n, Mixed b) { return oracle_many(a, n, b); }
extern "C" long double owned_list(int n) { long double list[4] = {1.0L, 2.5L, 3.0L * n, 0.1L}; return list[2] + list[3]; }
extern "C" long double owned_constant(int n) {
  constexpr auto pi = 3.141592653589793238462643383279502884197L; constexpr long double third = 1.0L / 3;
  return 0.25L * pi / n - third;
}
"""
REFERENCE = r"""#include <cmath>
#include <initializer_list>
struct Pair {long double value[2];};
extern "C" Pair owned_pair(Pair);
extern "C" Pair owned_pair_call(Pair);
extern "C" long double owned_pair_first(Pair);
struct Many {long double value[3]; int tag;};
struct Mixed {int tag; long double value; double tail[5];};
extern "C" Many owned_many(Many, int, Mixed);
extern "C" Many owned_many_call(Many, int, Mixed);
extern "C" long double owned_list(int);
extern "C" long double owned_constant(int);
extern "C" Many oracle_many(Many a, int n, Mixed b) {
  a.value[1] = a.value[0] * n + b.value; a.tag += b.tag + (int)b.tail[4]; return a;
}
extern "C" Pair oracle_pair(Pair a) { return Pair{{a.value[1],a.value[0]}}; }
int main(){
  long double precise=0x1.0000000000000002p0L;
  Pair a{{precise, -0.0L}};
  for(int i=0;i<64;i++){
    auto b=owned_pair(a),c=owned_pair_call(a);
    if(!std::signbit(b.value[0])||b.value[0]!=0.0L||b.value[1]!=precise)return 11;
    if(!std::signbit(c.value[0])||c.value[0]!=0.0L||c.value[1]!=precise)return 12;
    if(owned_pair_first(a)!=precise)return 13;
  }
  Many many{{precise, 2, 3}, 7}; Mixed mixed{3, 0.25L, {1, 2, 3, 4, 5}};
  for (auto call : {owned_many, owned_many_call}) {
    Many out = call(many, 5, mixed);
    if (out.value[0] != precise || out.value[1] != precise * 5 + 0.25L || out.value[2] != 3 || out.tag != 15) return 14;
  }
  if (owned_list(7) != 21.0L + 0.1L) return 15;
  if (owned_constant(6) != 0.25L * 3.141592653589793238462643383279502884197L / 6 - 1.0L / 3) return 16;
  return 0;
}
"""

@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
@pytest.mark.pcc_gate(unavailable=None if shutil.which("g++") else "requires Linux x86-64 C++ oracle")
@pytest.mark.parametrize("opt_level", [0, 2])
def test_ordinary_x87_record_matches_gcc(tmp_path, opt_level):
    gxx = shutil.which("g++")
    result = CEvaluator(target_triple=TARGET, backend="self").compile_translation_units(
        [TranslationUnit("owned.cpp", None, SOURCE)],
        use_system_cpp=False, use_compile_cache=False, frontend_opt_level=opt_level,
    )
    ir = result[0][1]
    assert "%pcc.c.sysv.complex_x87" not in ir
    obj = tmp_path / "owned.o"
    obj.write_bytes(emit_owned_object(ir, TARGET))
    source = tmp_path / "reference.cpp"
    source.write_text(REFERENCE)
    exe = tmp_path / "reference"
    subprocess.run([gxx, "-O2", source, obj, "-o", exe], check=True)
    subprocess.run([exe], check=True)


@pytest.mark.parametrize("source,reason", [
    ('struct Only { long double x; }; extern "C" Only f(Only x) { return x; }',
     "x86_fp80 value/ABI lowering"),
])
def test_unimplemented_x87_record_class_remains_explicit(source, reason):
    from pcc.backend import BackendUnavailable
    result = CEvaluator(target_triple=TARGET, backend="self").compile_translation_units(
        [TranslationUnit("boundary.cpp", None, source)],
        use_system_cpp=False, use_compile_cache=False, frontend_opt_level=0,
    )
    with pytest.raises(BackendUnavailable, match=reason):
        emit_owned_object(result[0][1], TARGET)
