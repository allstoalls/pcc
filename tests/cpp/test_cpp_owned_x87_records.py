"""C++ x87 record uses sret, not the C complex return convention."""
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
"""
REFERENCE = r"""#include <cmath>
struct Pair {long double value[2];};
extern "C" Pair owned_pair(Pair);
extern "C" Pair owned_pair_call(Pair);
extern "C" long double owned_pair_first(Pair);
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
