"""Context manager factories and methods of the compiler itself.

The owned contextlib is in the closure. Calling an imported factory must
use its wrapper. Exposing its generator as a direct call instead breaks
local object construction in the C++ frontend.
"""

from __future__ import annotations

import ast
import subprocess
from collections import ChainMap
from pathlib import Path

import pytest

from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]


def test_self_host_context_managers_export_the_decorated_binding(monkeypatch):
    from pcc.frontends.python.method_decorators import HIDDEN_METHOD_PREFIX
    from pcc.frontends.python.pipeline_context import build_closed_world_context
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    from scripts.probe_stage1_closure import _tightened_closure

    srcs, mods = _tightened_closure(str(ROOT / "pcc" / "__main__.py"))
    assert "pcc.frontends.c.codegen.c_unevaluated_types" in mods
    assert "contextlib" in mods
    factories, methods, providers = [], [], {}
    for src, mod in zip(srcs, mods, strict=True):
        text = Path(src).read_text(encoding="utf-8")
        if "contextmanager" not in text:
            continue
        tree = ast.parse(text)
        for owner in ast.walk(tree):
            if not isinstance(owner, (ast.ClassDef, ast.Module)):
                continue
            for item in owner.body:
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if any(ast.unparse(d) in ("contextmanager", "contextlib.contextmanager")
                       for d in item.decorator_list):
                    providers[mod] = src
                    if isinstance(owner, ast.ClassDef):
                        methods.append((mod, owner.name, item.name))
                    else:
                        factories.append((mod, item.name))
    assert ("pcc.frontends.cpp.list_objects", "owned") in factories
    assert ("pcc.frontends.cpp.outside_members", "OutsideDefinition", "names") in methods
    _, exports, _ = build_closed_world_context(list(providers.values()), list(providers))
    for mod, name in factories:
        info = exports[mod][name]
        assert info["semantic_decorator"] and info["needs_object"], (mod, name)
    for mod, cls, name in methods:
        # Only the hidden implementation may have a direct method entry.
        direct = {method["name"] for method in exports[mod][cls]["methods"]}
        assert name not in direct and HIDDEN_METHOD_PREFIX + name in direct, (mod, cls, name)


@pytest.mark.integration
def test_native_compiler_enters_imported_factories_for_object_lifetimes(
    native_pcc1_compiler, explicit_owned_runtime, tmp_path,
):
    from pcc.frontends.python.pipeline_targets import host_target_triple

    source = tmp_path / "lifetime.cpp"
    source.write_text("""
struct Item { int x; Item(int v): x(v) {} ~Item() {} };
Item make(int n) { return Item(n); }
int own(int n) { Item x = make(n); Item row[2] = {{n}, {n+1}}; return x.x + row[1].x; }
""")
    output = tmp_path / "lifetime.o"
    result = subprocess.run(
        [str(native_pcc1_compiler), "--target=" + host_target_triple(), "--backend=self", "--no-cache",
         "--emit-obj", str(output), str(source)],
        capture_output=True, text=True, timeout=90,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert output.stat().st_size > 0


class _Host:
    """The state the two scopes read and restore on a C code generator."""

    def __init__(self):
        from pcc.frontends.c.codegen.c_scope_context import NewScopeContext

        self._new_scope = NewScopeContext
        self.builder = "builder"
        self.env = ChainMap({"__typedef_T": "outer"})
        self._decl_ast_types = ChainMap()
        self._typedef_ast_types = ChainMap({"T": "outer-alias"})
        self._scope_id_counter = 7
        self._current_scope_id = 7
        self._unwind = None  # no C++ unwind regions
        self._vla_stack_base = None  # no variable-length arrays

    def new_scope(self):
        return self._new_scope(self)


def _mixin():
    from pcc.frontends.c.codegen.c_unevaluated_types import CUnevaluatedTypeMixin

    return CUnevaluatedTypeMixin


def test_unevaluated_scope_clears_the_builder_and_restores_everything():
    host = _Host()
    scope = _mixin()._unevaluated_declaration_scope
    with scope(host):
        assert host.builder is None
        assert host._unevaluated_binding_depth == 1
        assert host._scope_id_counter == 8
        host.env["inner"] = 1
        with scope(host):
            assert host._unevaluated_binding_depth == 2
        assert host._unevaluated_binding_depth == 1
        assert host.builder is None
    assert host.builder == "builder"
    assert host._unevaluated_binding_depth == 0
    assert host._scope_id_counter == 7
    assert host._current_scope_id == 7
    assert "inner" not in host.env


def test_unevaluated_scope_restores_state_when_the_body_raises():
    host = _Host()
    with pytest.raises(KeyError):
        with _mixin()._unevaluated_declaration_scope(host):
            host.env["inner"] = 1
            raise KeyError("x")
    assert host.builder == "builder"
    assert host._unevaluated_binding_depth == 0
    assert host._scope_id_counter == 7
    assert "inner" not in host.env


def test_typedef_definition_scope_resolves_the_declaring_scope_and_restores():
    host = _Host()
    host.env = host.env.new_child({"__typedef_T": "shadow"}).new_child({"x": 1})
    host._typedef_ast_types = host._typedef_ast_types.new_child({"T": "shadow-alias"}).new_child()
    env, aliases = host.env, host._typedef_ast_types
    with _mixin()._query_typedef_definition_scope(host, "T"):
        assert host.env["__typedef_T"] == "shadow"
        assert "x" not in host.env
        assert host._typedef_ast_types["T"] == "shadow-alias"
    assert host.env is env and host._typedef_ast_types is aliases
    with pytest.raises(ValueError):
        with _mixin()._query_typedef_definition_scope(host, "missing"):
            assert host.env["x"] == 1
            raise ValueError("y")
    assert host.env is env and host._typedef_ast_types is aliases
