"""C17 7.12.3 classifies the value in its own semantic floating format."""

import json
import os
from pathlib import Path
import subprocess

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.c.preprocessor import preprocess
from scripts.bootstrap_parity import native_environment
from scripts.numpy_private_config_plan import plan
from scripts.numpy_source_frontier import MANIFEST
from scripts.verify_nolibpython import check_native_linkage
from tests.owned_c_execution import compile_and_run_owned_c


TARGETS = ("arm64-apple-darwin", "x86_64-unknown-linux-gnu",
           "aarch64-unknown-linux-gnu", "x86_64-pc-windows-msvc")
STOCK = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"
PROGRAM = r"""
#include <math.h>
#if !__has_builtin(__builtin_isfinite) || !__has_builtin(__builtin_isinf)
#error missing infinity classification
#endif
#if !__has_builtin(__builtin_isnan) || !__has_builtin(__builtin_signbit)
#error missing NaN or sign classification
#endif
#if __has_builtin(__builtin_pcc_no_such_operation)
#error unknown builtin
#endif

static int reads;
static double current(double value) { ++reads; return value; }

int main(void) {
    volatile double zero = 0.0;
    double inf = 1.0 / zero;
    double nan = zero / zero;
    if (!isfinite(current(5.0)) || isfinite(inf) || isfinite(nan)) return 1;
    if (!isinf(current(-inf)) || isinf(zero) || isinf(nan)) return 2;
    if (!isnan(current(nan)) || isnan(inf) || isnan(zero)) return 3;
    if (!signbit(current(-zero)) || signbit(zero) || !signbit(-1.0f)) return 4;
    return reads == 4 ? 0 : 5;
}
"""
WIDE = """
int classify(long double x){
 return __builtin_isfinite(x) | (__builtin_isinf(x) << 1)
       | (__builtin_isnan(x) << 2) | (__builtin_signbit(x) << 3);
}
int main(void) {
    volatile long double large = 0x1p+1500L;
    volatile long double small = -0x1p-1500L;
    volatile long double zero = 0.0L;
    if (classify(large) != 1 || classify(-large) != 9) return 1;
    if (classify(small) != 9 || classify(zero) != 1) return 2;
    if (classify(-zero) != 9) return 3;
    if (classify(1.0L / zero) != 2 || classify(-1.0L / zero) != 10) return 4;
    if ((classify(zero / zero) & 7) != 4) return 5;
    return 0;
}
"""


def _ir(target, program):
    unit = TranslationUnit("classify.c", "classify.c", program)
    result = CEvaluator(target_triple=target, backend="self").compile_translation_units(
        [unit], use_system_cpp=False, use_compile_cache=False, frontend_opt_level=0,
    )
    return result[0][1]


@pytest.mark.parametrize("target", TARGETS)
def test_classification_queries_select_executable_operations(target):
    assert emit_owned_object(_ir(target, PROGRAM), target)
    constants = '#include <math.h>\ndouble angle(double x) { return x * M_PI_2 * M_LOG2E; }'
    if "windows" in target:
        constants = "#define _USE_MATH_DEFINES\n" + constants
    assert emit_owned_object(_ir(target, constants), target)
    source = """
#define __builtin_isinf other
#define OTHER __builtin_isinf
#if __has_builtin(__builtin_isinf) && !__has_builtin(OTHER)
int found;
#endif
"""
    assert "int found;" in preprocess(source, target_triple=target)


def _stock_queries():
    cases = [p for p in plan(STOCK, json.loads(MANIFEST.read_bytes()))["probes"]
             if p["kind"] == "function" and not p["mandatory"] and not p["define"]]
    assert {p["name"] for p in cases} == {"isfinite", "isinf", "isnan", "signbit"}
    return cases


def test_all_four_stock_macro_queries_compile():
    for query in _stock_queries():
        text = _ir(TARGETS[0], query["fallback"])
        assert emit_owned_object(text, TARGETS[0])


@pytest.mark.parametrize("target,format_name,index", [
    ("x86_64-unknown-linux-gnu", "x86_fp80", 4),
    ("aarch64-unknown-linux-gnu", "fp128", 7),
    ("x86_64-w64-windows-gnu", "x86_fp80", 4),
])
def test_wide_classification_preserves_the_format_in_ir(target, format_name, index):
    text = _ir(target, WIDE.split("int main")[0])
    assert "fptrunc" not in text and "bitcast " + format_name not in text
    assert "fcmp oeq " + format_name in text and "fcmp une " + format_name in text
    assert any("getelementptr i16," in line and line.endswith(f"i64 {index}") for line in text.splitlines())
    if target == "x86_64-unknown-linux-gnu":
        assert emit_owned_object(text, target)


@pytest.mark.parametrize("args", ("", "1.0, 2.0"))
def test_malformed_builtin_does_not_drop_arguments(args):
    with pytest.raises(CodegenError, match="classification requires one argument"):
        _ir(TARGETS[0], f"int main(void) {{ return __builtin_signbit({args}); }}")


def test_classification_executes_with_one_evaluation_per_call():
    result = compile_and_run_owned_c(PROGRAM)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_a_finite_extended_value_does_not_become_infinite():
    result = compile_and_run_owned_c(WIDE)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


@pytest.mark.integration
@pytest.mark.pcc_gate(probe="pcc1")
def test_pcc1_selects_the_same_classification_branch(tmp_path, pcc_runtime_archive):
    from tests.c.test_pcc1_owns_c_compilation import PCC1

    env = native_environment(dict(os.environ, PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive)), tmp_path)
    check_native_linkage(PCC1)
    cases = {"classify": PROGRAM, **{p["name"]: p["fallback"] for p in _stock_queries()}}
    for name, program in cases.items():
        source = tmp_path / (name + ".c")
        target = tmp_path / (name + ".exe" if os.name == "nt" else name)
        source.write_text(program)
        built = subprocess.run([str(PCC1), "--backend=self", "--no-cache", str(source), "-o", str(target)],
                               env=env, capture_output=True, text=True, timeout=90)
        assert built.returncode == 0, (name, built.stdout, built.stderr)
        check_native_linkage(target)
        result = subprocess.run([str(target)], env=env, capture_output=True, text=True, timeout=20)
        assert (result.returncode, result.stdout, result.stderr) == (0, "", ""), name
