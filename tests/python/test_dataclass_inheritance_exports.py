"""Dataclass fields follow declarations across export shards and class aliases."""

from types import SimpleNamespace
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline_context import build_closed_world_context


def _sources(directory, sources):
    paths = []
    for name, source in sources.items():
        path = directory / (name + ".py")
        path.write_text(source, encoding="utf-8")
        paths.append(str(path))
    return paths


def _signature(info):
    init = next(m for m in info["methods"] if m["name"] == "__init__")
    assert len(init["param_types"]) == len(init["call_sig"])
    return tuple(arg["name"] for arg in init["call_sig"])


@pytest.mark.parametrize("depth", [1, 4, 16])
def test_diamond_exports_and_external_declarations_share_ancestors(tmp_path, depth):
    from pcc.frontends.python.codegen.class_gen import ClassLowering, ir

    source = "from dataclasses import dataclass\n@dataclass\nclass D0:\n    value: str\n"
    for level in range(1, depth + 1):
        source += (
            f"@dataclass\nclass Left{level}(D{level - 1}): pass\n"
            f"@dataclass\nclass Right{level}(D{level - 1}): pass\n"
            f"@dataclass\nclass D{level}(Left{level}, Right{level}): pass\n"
        )
    paths = _sources(tmp_path, {"model": source})
    _, exports, _ = build_closed_world_context(paths, ["model"])
    leaf = "D" + str(depth)
    info = exports["model"][leaf]
    assert _signature(info) == ("self", "value")
    assert info["field_names"] == ("value",)
    assert info["field_types"] == (("value", ("str",)),)

    class CountingLowering(ClassLowering):
        calls = 0

        def declare_extern_class(self, *args, **kwargs):
            self.calls += 1
            assert self.calls <= 4 * depth + 1
            return super().declare_extern_class(*args, **kwargs)

    lower = CountingLowering(SimpleNamespace(
        ast_module=SimpleNamespace(name="app"), module=ir.Module(name="app"),
        _native_module_exports=exports, _should_box_python_ints=lambda: True,
        _abi_ir_type=lambda *args, **kwargs: ir.IntType(8).as_pointer(),
    ))
    imported = lower.declare_extern_class("model", leaf, info["field_names"], info["methods"])
    assert tuple(arg.name for arg in imported.dataclass_init_args) == ("self", "value")


def test_export_order_and_explicit_constructor_are_independent(tmp_path):
    sources = {
        "model": """from dataclasses import dataclass
@dataclass
class Base:
    x: str
    def __init__(self, payload):
        self.x = payload
@dataclass
class Left(Base):
    y: int
@dataclass
class Right(Base):
    z: str
""",
        "child": """from dataclasses import dataclass
from model import Left as Alias, Right
@dataclass
class Child(Alias, Right):
    x: int
    tail: str
""",
    }
    _, exports, _ = build_closed_world_context(_sources(tmp_path, sources), list(sources))
    assert _signature(exports["model"]["Base"]) == ("self", "payload")
    assert _signature(exports["model"]["Left"]) == ("self", "x", "y")
    child = exports["child"]["Child"]
    assert _signature(child) == ("self", "x", "z", "y", "tail")
    assert dict(child["field_types"])["x"] == ("int", 64, True)


def test_imported_dataclass_fields_execute(tmp_path, python_program_compiler, pcc_runtime_archive):
    sources = {
        "model": """from dataclasses import dataclass, field
@dataclass(frozen=True)
class Base:
    token: object
    name: str
    args: tuple
    value: str | None
@dataclass
class Options:
    key: str
    values: list = field(default_factory=list)
""",
        "child": """from dataclasses import dataclass
from model import Base as Alias, Options
@dataclass(frozen=True)
class Expansion(Alias):
    path: tuple
    label: str
@dataclass
class More(Options):
    active: bool = True
""",
        "consumer": """from child import Expansion, More
def run():
    token = object()
    plan = Expansion(token, "output", ("a",), None, ("std", "io"), "label")
    print(plan.token is token, plan.name, plan.args, plan.value, plan.path, plan.label)
    first = More("one")
    first.values.append("x")
    second = More(key="two")
    print(first.key, first.values, second.key, second.values, second.active)
run()
""",
    }
    app = _sources(tmp_path, sources)[-1]
    reference = subprocess.run([sys.executable, app], capture_output=True, timeout=30, check=True)
    binary = tmp_path / "app"
    python_program_compiler(app, str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    native = subprocess.run([str(binary)], capture_output=True, timeout=30)
    assert native.returncode == 0, native.stderr
    assert native.stdout == reference.stdout
