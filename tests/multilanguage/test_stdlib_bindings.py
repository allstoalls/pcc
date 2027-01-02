"""One numeric operation through all twelve source entries and the actual runtime.

The C99 <math.h> functions and Python math wrappers have static signatures.
Other frontends select operations from the same catalog during lowering.
The native checks compare an observable result, independently of naming or IR.
"""
import ast
import os
from pathlib import Path
import subprocess

import pytest

from pcc.driver.cli_core import cli_main
from pcc.driver.cli_program_link import DARWIN, LINUX, PROGRAM_TARGETS
from pcc.ir import stdlib_bindings as bindings
from pcc.ir.compat import ir
from scripts.gen_stdlib_bindings import FILES, render

ROOT = Path(__file__).resolve().parents[2]


def test_static_declarations_match_runtime():
    for path, languages in FILES.items():
        source = (ROOT / "pcc" / path).read_text(encoding="utf-8")
        for language in languages:
            assert render(source, language) == source, "run scripts/gen_stdlib_bindings.py"


def test_providers_have_real_pcc_python_exports():
    """Read both kinds of exported signatures independently of the generator."""
    from pcc.frontends.python.owned_runtime_build import runtime_modules

    directory = ROOT / "pcc/runtime"
    found = {}
    for name in {spec.module for spec in bindings.PROVIDERS.values()}:
        for target in PROGRAM_TARGETS:
            assert name in runtime_modules(str(directory), target)
        for fn in ast.parse((directory / "py" / (name + ".py")).read_text()).body:
            if not isinstance(fn, ast.FunctionDef):
                continue
            for dec in fn.decorator_list:
                if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Name):
                    continue
                if dec.func.id not in ("c_abi_export", "c_abi_typed_export"):
                    continue
                symbol = ast.literal_eval(dec.args[0])
                if symbol not in bindings.PROVIDERS:
                    continue
                if dec.func.id == "c_abi_export":
                    types = {"float": "f64", "i64": "i64"}
                    args = tuple(types[arg.annotation.id] for arg in fn.args.args)
                    result = types[fn.returns.id]
                else:
                    result, args = map(ast.literal_eval, dec.args[1:])
                assert symbol not in found
                found[symbol] = name, args, result
    assert found == {
        name: (spec.module, tuple("ptr" if k.endswith("_bytes") else k for k in spec.arguments), spec.result)
        for name, spec in bindings.PROVIDERS.items()
    }


def test_conflicting_definition_and_signature_are_refused():
    module = ir.Module()
    module.triple = DARWIN
    sqrt = bindings.declare(module, "sqrt")
    assert bindings.declare(module, "sqrt") is sqrt
    ir.Function(module, ir.FunctionType(ir.IntType(64), []), "sin")
    with pytest.raises(ValueError, match="incompatible"):
        bindings.declare(module, "sin")
    sqrt.append_basic_block("user_definition")
    with pytest.raises(ValueError, match="incompatible"):
        bindings.declare(module, "sqrt")
    with pytest.raises(ValueError, match="unknown"):
        bindings.declare(module, "unlisted")
    with pytest.raises(ValueError, match="wrong arguments"):
        bindings.call(module, None, "cos", [ir.Constant(ir.IntType(32), 0)])
    assert "cos" not in module.globals


@pytest.mark.parametrize("target", PROGRAM_TARGETS)
def test_word_and_math_provider_objects(target):
    """Check source to object without requiring a foreign archive or claiming execution."""
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go import compile_go
    from pcc.frontends.rust import compile_rust

    go = compile_go('package main; import "math"; import "math/bits"; '
                    'func main(){println(bits.OnesCount64(7), math.Sin(1)>0)}', target_triple=target)
    rust = compile_rust('fn main(){println!("{} {}", 7u64.count_ones(), f64::sin(1.0)>0.0);}',
                        target_triple=target)
    for module in (go, rust.module):
        for symbol in ("sin", "pcc_bits_ones"):
            assert module.globals[symbol].function_type == bindings.signature(bindings.provider(symbol))
        assert module.requires_stdlib_runtime
        assert emit_owned_object(str(module), target)


def test_explicit_calls_cannot_change_a_registered_abi():
    from pcc.frontends.typescript.lowering import compile_source
    from pcc.frontends.source_tree import SourceError

    with pytest.raises(SourceError, match="incompatible standard library ABI"):
        compile_source('import {call} from "pcc:system"; call("pcc_units_digit", "f64", "i64", 3)',
                       "caller.ts", LINUX)


# sin(1) lies strictly between 0 and 1. cos(0) == 1 distinguishes a real
# implementation from a stub that always returns zero. The Go built-in uses stderr.
PROGRAMS = {
    "python": ("main.py", "import math\ndef f(x):\n    return math.sin(x) > 0 and math.cos(0) == 1\nprint(42 if f(1) else 0)\n"),
    "c": ("main.c", '#include <math.h>\n#include <stdio.h>\nint main(void) { volatile double x = 1; '
          'printf("%d\\n", sin(x) > 0 && cos(x - 1) == 1 ? 42 : 0); return 0; }\n'),
    "cpp": ("main.cpp", '#include <cmath>\n#include <cstdio>\nint main() { volatile double x = 1; '
            'std::printf("%d\\n", std::sin(x) > 0 && std::cos(x - 1) == 1 ? 42 : 0); return 0; }\n'),
    "go": ("main.go", 'package main\nimport m "math"\nfunc main(){ if m.Sin(1) > 0 && m.Cos(0) == 1 { println(42) } }\n'),
    "rust": ("main.rs", 'fn f(x:f64)->bool{x.sin()>0.0 && f64::cos(x-1.0)==1.0}\n'
             'fn main(){println!("{}", if f(1.0) {42} else {0});}\n'),
    "java": ("Main.java", 'public class Main { public static void main(String[] args) { '
             'if (Math.sin(1) > 0 && Math.cos(0) == 1) System.out.println(42); } }\n'),
    "scala": ("Main.scala", 'object Main { def main(args: Array[String]): Unit = { '
              'println(if (math.sin(1) > 0 && math.cos(0) == 1) 42 else 0) } }\n'),
    "typescript": ("main.ts", 'console.log(Math.sin(1) > 0 && Math.cos(0) === 1 ? 42 : 0)\n'),
    "scheme": ("main.scm", '(display (if (and (> (flsin 1.0) 0) (= (flcos 0.0) 1)) 42 0)) (newline)\n'),
    "ocaml": ("main.ml", 'let () = print_int (if sin 1.0 > 0.0 && cos 0.0 = 1.0 then 42 else 0); print_newline ()\n'),
    "prolog": ("main.pl", ':- initialization((A is sin(1), B is cos(0), A > 0, B =:= 1, write(42), nl)).\n'),
    "haskell": ("Main.hs", 'main :: IO ()\nmain = print (if sin (1 :: Double) > 0 && cos (0 :: Double) == 1 then (42 :: Int) else 0)\n'),
}


@pytest.mark.integration
@pytest.mark.parametrize("language", PROGRAMS)
def test_offline_program(language, tmp_path, pcc_runtime_archive, monkeypatch):
    name, text = PROGRAMS[language]
    source = tmp_path / name
    source.write_text(text, encoding="utf-8")
    output = tmp_path / ("program.exe" if os.name == "nt" else "program")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    for variable in ("GOROOT", "GOMODCACHE", "CARGO_HOME", "RUSTUP_HOME", "PCC_RUST_LIBRARY", "PCC_GO_LIBRARY"):
        monkeypatch.setenv(variable, str(tmp_path / "absent"))
    if language in ("go", "rust"):
        monkeypatch.setenv("PATH", "")
    assert cli_main([str(source), "-o", str(output)]) == 0
    result = subprocess.run([str(output)], cwd=tmp_path, timeout=20, capture_output=True, text=True)
    expected = ("", "42\n") if language == "go" else ("42\n", "")
    assert (result.returncode, result.stdout, result.stderr) == (0, *expected)
