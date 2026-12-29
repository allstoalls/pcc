"""Complex layout queries, and refusal on targets without complex lowering.

C11 N1570 6.2.5p13: a complex type has the representation and alignment
of a two-element array of its corresponding real type. Direct builtin
sizeof/alignof and unused file-scope typedefs work on every target. Values
work on the targets test_c_complex_values.py covers; elsewhere every use
must be refused before a pass can drop it.
"""
from pathlib import Path
import platform
import shutil
import subprocess
import sys

import pytest

from pcc.driver.project import TranslationUnit
from pcc.frontends.c.c_abi_layout import builtin_scalar_layout
from pcc.frontends.c.codegen.c_codegen import CCodeGenerator
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.codegen.c_layout import is_complex_ir_type, is_struct_ir_type
from pcc.frontends.c.codegen.c_types import get_ir_type_from_names
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.c.parse import make_c_parser
from pcc.frontends.c.ssa.builder import SSABuilder

TARGET = "x86_64-unknown-linux-gnu"
UNQUALIFIED_TARGET = "x86_64-pc-windows-msvc"
GAP = "C complex types are not implemented"


@pytest.mark.parametrize("target,ld_size,ld_align", [
    ("x86_64-unknown-linux-gnu",32,16), ("aarch64-unknown-linux-gnu",32,16),
    ("arm64-apple-darwin",16,8), ("x86_64-w64-windows-gnu",32,16),
    ("x86_64-pc-windows-msvc",16,8),
])
def test_direct_unevaluated_complex_queries_owned_ir(target, ld_size, ld_align):
    from pcc.frontends.c.evaluator.c_evaluator import _compile_preprocessed_translation_unit_artifact
    from pcc.frontends.c.passes import PassContext, PassPipeline
    from pcc.frontends.c.passes.ssa_bootstrap import SSABootstrapPass
    from pcc.backend.owned_object_emit import emit_owned_object
    expected = (8,4,16,8,ld_size,ld_align)
    source = """
        int f0(void){return sizeof(float _Complex);}
        int f1(void){return _Alignof(float _Complex);}
        int f2(void){return sizeof(const _Complex double);}
        int f3(void){return _Alignof(volatile double _Complex);}
        int f4(void){return sizeof(long double _Complex);}
        int f5(void){return _Alignof(_Complex long double);}
    """
    for use_ssa in (False, True):
        pipeline = PassPipeline()
        if use_ssa:
            pipeline.add_high(SSABootstrapPass())
        context = PassContext()
        artifact = _compile_preprocessed_translation_unit_artifact(
            "complex_query", source, target_triple=target,
            pass_pipeline=pipeline, pass_ctx=context,
        )
        import re
        for index,value in enumerate(expected):
            body = re.search(r"^define[^\n]*@f"+str(index)+r"\([^\n]*\)[^\n]*\{\n(.*?)^\}",artifact["ir_text"],re.M|re.S)
            assert body is not None, artifact["ir_text"]
            assert ("trunc i64 "+str(value)+" to i32" in body[1]
                    or "ret i32 "+str(value) in body[1])
            if use_ssa and index % 2 == 0:
                # The existing C SSA owner does not yet lower _Alignof,
                # so those functions intentionally use the validated AST path.
                assert context.ssa_functions["f"+str(index)].blocks[-1].terminator.value.value == value
        assert emit_owned_object(artifact["ir_text"],target)


SOURCES = (
    ("sizeof-expression-cast", "int f(void){return sizeof((float _Complex)1);}"),
    ("sizeof-array", "int f(void){return sizeof(float _Complex[2]);}"),
    ("sizeof-pointer", "int f(void){return sizeof(float _Complex*);}"),
    ("return", "double _Complex f(void){return 1.0;}"),
    ("parameter", "int f(float _Complex x){return 0;}"),
    ("global", "float _Complex value;"),
    ("extern", "extern float _Complex value; int f(void){return 0;}"),
    ("local-unused", "int f(void){float _Complex value;return 0;}"),
    ("typedef-unused", "typedef long double _Complex Value; int f(void){return 0;}"),
    ("typedef-used", "typedef float _Complex Value; int f(void){return sizeof(Value);}"),
    ("record", "struct S{float _Complex value;}; int f(void){return 0;}"),
    ("array", "int f(void){float _Complex value[2];return 0;}"),
    ("pointer", "int f(float _Complex *p){return 0;}"),
    ("call", "extern void g(float _Complex); int f(void){g(1.0f);return 0;}"),
    ("cast", "int f(void){return (int)(double _Complex)1;}"),
    ("dead", "int f(void){if(0){float _Complex x;}return 0;}"),
)


@pytest.mark.parametrize("name,source", SOURCES, ids=[row[0] for row in SOURCES])
def test_complex_rejected_by_public_owner_before_ast_passes(name, source, tmp_path, monkeypatch):
    from pcc.frontends.c.passes import PassPipeline
    if name == "typedef-unused":
        # A declaration-only file-scope alias needs no complex lowering.
        from pcc.backend.owned_object_emit import emit_owned_object
        from pcc.backend.elf_x86_64 import parse_relocatable
        path = tmp_path / (name + ".c")
        path.write_text(source)
        compiler = CEvaluator(backend="self", target_triple=TARGET)
        units = compiler.compile_translation_units(
            [TranslationUnit(path.name, str(path), source)],
            use_system_cpp=False, use_compile_cache=False, frontend_opt_level=2)
        obj = parse_relocatable(emit_owned_object(units[0][1], TARGET))
        assert "f" in {symbol.name for symbol in obj.symbols if symbol.section_index}
        assert not any(symbol.name == "Value" for symbol in obj.symbols)
        return
    # A dead declaration must be denied before an optimization can drop it.
    def forbidden(*args, **kwargs):
        pytest.fail("complex type reached AST optimization")
    monkeypatch.setattr(PassPipeline, "run_high_tier", forbidden)
    path = tmp_path / (name + ".c")
    path.write_text(source)
    compiler = CEvaluator(backend="self", target_triple=UNQUALIFIED_TARGET)
    with pytest.raises(CodegenError, match=GAP):
        compiler.compile_translation_units(
            [TranslationUnit(path.name, str(path), source)],
            use_system_cpp=False, use_compile_cache=False,
            frontend_opt_level=2)


@pytest.mark.parametrize("name,source", SOURCES, ids=[row[0] for row in SOURCES])
def test_complex_rejected_by_direct_codegen_owner(name, source):
    ast = make_c_parser().parse(source, name + ".c")
    generator = CCodeGenerator(translation_unit_name=name + ".c")
    generator.set_target_text(UNQUALIFIED_TARGET, "")
    if name == "typedef-unused":
        generator.generate_code(ast)
        # The alias is still a genuine C declaration, not a fake scalar.
        declared = generator._lookup_typedef_ast_type("Value")
        assert tuple(sorted(declared.type.names)) == ("_Complex", "double", "long")
        return
    with pytest.raises(CodegenError, match=GAP):
        generator.generate_code(ast)


@pytest.mark.parametrize("target", (
    "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu",
    "arm64-apple-darwin", "x86_64-w64-windows-gnu",
))
@pytest.mark.parametrize("names", (
    ("float", "_Complex"), ("_Complex", "double"), ("_Complex",),
    ("long", "double", "_Complex"),
))
def test_complex_layout_and_ir_projection_separate(target, names):
    from pcc.frontends.c.c_abi_layout import long_double_width
    real_size = 4 if "float" in names else (16 if "long" in names and long_double_width(target) != 64 else 8)
    ir_type = get_ir_type_from_names(list(names), target)
    # A distinct type: never a real scalar, and not an ordinary struct.
    assert is_complex_ir_type(ir_type) and not is_struct_ir_type(ir_type)
    layout = builtin_scalar_layout(list(names), target)
    assert (layout.size, layout.alignment) == (2*real_size, real_size)
    assert SSABuilder._builtin_type_size(list(names), target) == 2*real_size
    assert SSABuilder._builtin_type_align(list(names), target) == real_size


@pytest.mark.parametrize("type_name", ("int _Complex", "unsigned float _Complex", "float _Complex _Complex"))
def test_invalid_complex_spelling_stays_rejected(type_name):
    with pytest.raises(ValueError,match="unsupported C complex type"):
        builtin_scalar_layout(type_name.split(),TARGET)
    ast=make_c_parser().parse("int f(void){return sizeof("+type_name+");}")
    generator=CCodeGenerator()
    generator.set_target_text(TARGET,"")
    with pytest.raises(CodegenError,match="unsupported C complex type"):
        generator.generate_code(ast)


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_independent_c17_reference_complex_representation(tmp_path):
    # Real GCC reference only. The owned <complex.h> and Meson type gate are
    # still unimplemented; these bytes are not a PCC config/header generator.
    compiler = shutil.which("gcc")
    assert compiler
    source = r"""
#include <complex.h>
#include <stdio.h>
int main(void) {
    printf("%zu %zu %zu %zu %zu %zu\n",
           sizeof(complex float), _Alignof(complex float),
           sizeof(complex double), _Alignof(complex double),
           sizeof(complex long double), _Alignof(complex long double));
    return 0;
}
"""
    path = tmp_path / "reference.c"
    path.write_text(source)
    binary = tmp_path / "reference"
    command = [compiler, "-std=c17", "-pedantic-errors", str(path), "-o", str(binary)]
    build = subprocess.run(command, capture_output=True, timeout=20)
    (tmp_path / "build.stdout").write_bytes(build.stdout)
    (tmp_path / "build.stderr").write_bytes(build.stderr)
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(binary)], capture_output=True, timeout=5)
    (tmp_path / "reference.stdout").write_bytes(run.stdout)
    (tmp_path / "reference.stderr").write_bytes(run.stderr)
    assert (run.returncode, run.stdout, run.stderr) == (0, b"8 4 16 8 32 16\n", b"")


def test_original_numpy_meson_has_type_probe_uses_owned_c_complex_header(tmp_path, monkeypatch):
    import ast
    import hashlib

    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.c.evaluator.c_evaluator import _compile_preprocessed_translation_unit_artifact
    from pcc.frontends.c.preprocessor import preprocess

    root = Path(__file__).resolve().parents[2]
    mixin = root / "projects/numpy-2.4.4/vendored-meson/meson/mesonbuild/compilers/mixins/clike.py"
    raw = mixin.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "98edd10882878b80fc1ee2430be5d7dcac014771de2cf86e1cdfcf2d87164748"
    # Reconstruct the exact pinned Meson f-string from its AST without
    # importing Meson or replacing its probe with a weaker C fragment.
    tree = ast.parse(raw)
    candidates = [node for node in ast.walk(tree)
                  if isinstance(node, ast.FunctionDef) and node.name == "has_type"]
    assert len(candidates) == 1
    templates = [node.value for node in candidates[0].body
                 if isinstance(node, ast.Assign) and isinstance(node.value, ast.JoinedStr)]
    assert len(templates) == 1
    template = templates[0]
    def stock_probe(typename):
        fields = {"prefix": "#include <complex.h>", "typename": typename}
        source = []
        for part in template.values:
            if isinstance(part, ast.Constant):
                assert isinstance(part.value, str)
                source.append(part.value)
            else:
                assert isinstance(part, ast.FormattedValue)
                assert part.conversion == -1 and part.format_spec is None
                assert isinstance(part.value, ast.Name)
                source.append(fields.pop(part.value.id))
        assert not fields
        return "".join(source)

    def forbidden(*args, **kwargs):
        pytest.fail("owned C type query invoked an external compiler")
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    for index, typename in enumerate(("complex float", "complex double", "complex long double")):
        source = stock_probe(typename)
        processed = preprocess(source, target_triple=TARGET)
        assert "_Complex" in processed and " complex " not in processed
        artifact = _compile_preprocessed_translation_unit_artifact(
            "stock_meson_has_type", processed, target_triple=TARGET)
        payload = emit_owned_object(artifact["ir_text"], TARGET)
        assert payload.startswith(b"\x7fELF")
        (tmp_path / f"stock_has_type_{index}.c").write_text(source)
        (tmp_path / f"stock_has_type_{index}.o").write_bytes(payload)
    source = preprocess("#include <complex.h>\ncomplex float value;\n", target_triple=TARGET)
    artifact = _compile_preprocessed_translation_unit_artifact(
        "complex_value", source, target_triple=TARGET)
    assert emit_owned_object(artifact["ir_text"], TARGET).startswith(b"\x7fELF")
