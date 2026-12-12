"""A qualified annotation names the module its import binds, not the alias.

PEP 484 annotations are expressions: in ``from pcc.ir.compat import ir``,
``ir.Value`` names pcc.ir.ir's Value; after ``import pkg.m_a as ma``,
``ma.A`` names pkg.m_a's A. An exported signature is qualified through the
owner's imports (pipeline_exports._qualify_export_type_descriptor), so a
method of another module returning ``ir.Value`` arrives as
ClassType(Value, pcc.ir.ir). Type inference kept the local spelling,
ClassType(Value, ir), when no compiled class matched the alias path, and
``return other.make()`` from a function annotated ``-> ir.Value`` failed
with "return type mismatch: expected 'Value', got 'Value'". Compiling
pcc's own codegen/native_modules.py with pcc stopped there. The local
qualifier is now resolved through the same import bindings.
"""

import os
import textwrap

from pcc.frontends.python.pipeline_context import compile_contextual_per_module_fallback_counts


def _compile(tmp_path, sources, targets):
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    names, paths = [], []
    for name, source in sources.items():
        path = package / (name + ".py")
        path.write_text(textwrap.dedent(source).lstrip())
        names.append("pkg." + name)
        paths.append(str(path))
    out = tmp_path / "out"
    out.mkdir()
    counts = compile_contextual_per_module_fallback_counts(
        paths, names, ["pkg." + target for target in targets],
        ir_scaffold_mode="on", emit_ir_dir=str(out),
    )
    errors = {name: (out / name).read_text() for name in os.listdir(out) if name.endswith(".error.txt")}
    return counts, errors


def test_facade_module_annotation_matches_an_exported_return(tmp_path):
    counts, errors = _compile(tmp_path, {
        "m_a": """
            from pcc.ir.compat import ir


            class A:
                def make(self, n: int) -> ir.Value:
                    return ir.Constant(ir.IntType(64), n)
            """,
        "m_b": """
            from typing import Optional

            from pcc.ir.compat import ir
            from pkg.m_a import A


            class B:
                def __init__(self) -> None:
                    self.a = A()

                def f(self, n: int) -> Optional[ir.Value]:
                    if n < 0:
                        return None
                    return self.a.make(n)
            """,
    }, ["m_b"])
    assert (counts, errors) == ({"pkg.m_b": 0}, {})


def test_module_alias_annotation_resolves_to_the_compiled_class(tmp_path):
    counts, errors = _compile(tmp_path, {
        "m_a": """
            class A:
                def __init__(self, n: int) -> None:
                    self.n = n


            def make(n: int) -> A:
                return A(n)
            """,
        "m_b": """
            import pkg.m_a as ma


            def twice(n: int) -> ma.A:
                return ma.make(n + n)


            def value(n: int) -> int:
                return twice(n).n
            """,
    }, ["m_b"])
    assert (counts, errors) == ({"pkg.m_b": 0}, {})
