"""Constructor cleanup must not erase a native field's runtime value domain."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.py_ast import ClassDef, DynType, FuncDef, Return
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module


_WRITES = (
    "self.provider = None\nself.provider = Provider()\nself.provider = None",
    "self.provider = Provider()\nif disabled:\n    self.provider = None",
    "self.provider = None\nif not disabled:\n    self.provider = Provider()",
    "self.provider = None\ntry:\n    self.provider = Provider()\nexcept Exception:\n    self.provider = None\n    raise",
    "self.provider = None\nself.provider = make_provider()",
)


def _schema_source(writes):
    return (
        "class Provider:\n    pass\n\n"
        "def make_provider():\n    return Provider()\n\n"
        "class Owner:\n"
        "    def __init__(self, disabled: bool = False):\n"
        + textwrap.indent(writes, "        ") + "\n"
        "    def get_provider(self):\n        return self.provider\n"
    )


@pytest.mark.parametrize("writes", _WRITES, ids=("cleanup", "value-first", "none-first", "exception-cleanup", "unknown-producer"))
def test_nullable_constructor_field_joins_all_writes(writes):
    source = _schema_source(writes)
    typed = infer_module(parse_and_lift(source, "nullable.py", "nullable"))
    owner = next(stmt for stmt in typed.body if isinstance(stmt, ClassDef) and stmt.name == "Owner")
    method = next(stmt for stmt in owner.body if isinstance(stmt, FuncDef) and stmt.name == "get_provider")
    result = next(stmt.value for stmt in method.body if isinstance(stmt, Return))
    assert isinstance(result.ty, DynType), result.ty


@pytest.mark.parametrize("writes", _WRITES, ids=("cleanup", "value-first", "none-first", "exception-cleanup", "unknown-producer"))
def test_exported_nullable_constructor_field_matches_local_schema(tmp_path, writes):
    path = tmp_path / "nullable.py"
    path.write_text(_schema_source(writes), encoding="utf-8")
    _, exports, _ = build_closed_world_context([str(path)], ["nullable"])
    owner = exports["nullable"]["Owner"]
    assert "provider" in owner["field_names"]
    assert dict(owner["field_types"]).get("provider", ("dyn",)) == ("dyn",)


def test_nullable_export_is_inherited_without_mutating_base_schema(tmp_path):
    source = """
class Provider:
    pass
class Base:
    def __init__(self):
        self.provider = Provider()
class OptionalOwner(Base):
    def __init__(self):
        self.provider = Provider()
        self.provider = None
class Child(OptionalOwner):
    pass
""".lstrip()
    path = tmp_path / "nullable.py"
    path.write_text(source, encoding="utf-8")
    _, exports, _ = build_closed_world_context([str(path)], ["nullable"])
    classes = exports["nullable"]
    assert dict(classes["Base"]["field_types"])["provider"][0] == "class"
    assert dict(classes["OptionalOwner"]["field_types"])["provider"] == ("dyn",)
    assert dict(classes["Child"]["field_types"])["provider"] == ("dyn",)


@pytest.mark.parametrize("writes, kind", (
    ("self.provider = None\nself.provider = None", "NoneType"),
    ("self.provider = Provider()\nself.provider = Provider()", "ClassType"),
))
def test_single_constructor_domain_keeps_its_type(writes, kind):
    source = _schema_source(writes)
    typed = infer_module(parse_and_lift(source, "nullable.py", "nullable"))
    owner = next(stmt for stmt in typed.body if isinstance(stmt, ClassDef) and stmt.name == "Owner")
    method = next(stmt for stmt in owner.body if isinstance(stmt, FuncDef) and stmt.name == "get_provider")
    result = next(stmt.value for stmt in method.body if isinstance(stmt, Return))
    assert type(result.ty).__name__ == kind


@pytest.mark.parametrize("default_first", [True, False])
@pytest.mark.parametrize("scalar", ["bool", "int", "float"])
def test_none_class_default_survives_scalar_writes(tmp_path, default_first, scalar):
    declaration = "    value = None\n"
    write = f"    def set_value(self, other: {scalar}):\n        self.value = other\n"
    source = "class Holder:\n" + (declaration + write if default_first else write + declaration)
    source += "    def read(self):\n        return self.value\n"
    path = tmp_path / "holder.py"
    path.write_text(source, encoding="utf-8")
    typed = infer_module(parse_and_lift(source, str(path), "holder"))
    owner = next(node for node in typed.body if isinstance(node, ClassDef))
    read = next(m for m in owner.body if isinstance(m, FuncDef) and m.name == "read")
    assert isinstance(read.body[0].value.ty, DynType)
    _, exports, _ = build_closed_world_context([str(path)], ["holder"])
    assert dict(exports["holder"]["Holder"]["field_types"])["value"] == ("dyn",)


@pytest.mark.parametrize("base", ["Base", "Alias", "provider.Base"])
@pytest.mark.parametrize("override", ["", "    value: int\n", "    value = 4\n"])
def test_inherited_none_is_visible_before_instance_writes(tmp_path, base, override):
    provider = tmp_path / "provider.py"
    provider.write_text("class Base:\n    value = None\n", encoding="utf-8")
    source = {
        "Base": provider.read_text(encoding="utf-8"),
        "Alias": "from provider import Base as Alias\n",
        "provider.Base": "import provider\n",
    }[base]
    source += f"class Middle({base}):\n    pass\nclass Leaf(Middle):\n" + override
    source += "    def set_value(self, n: int):\n        self.value = n\n"
    source += "    def read(self):\n        return self.value\n"
    path = tmp_path / "consumer.py"
    path.write_text(source, encoding="utf-8")
    paths, names = [str(path)], ["consumer"]
    if base != "Base":
        paths.append(str(provider))
        names.append("provider")
    _, exports, _ = build_closed_world_context(paths, names)
    external = {k: v for k, v in exports.items() if k != "consumer"}
    typed = infer_module(parse_and_lift(source, str(path), "consumer"),
                         external_exports=external, own_exports=exports["consumer"])
    leaf = next(n for n in typed.body if isinstance(n, ClassDef) and n.name == "Leaf")
    read = next(m for m in leaf.body if isinstance(m, FuncDef) and m.name == "read")
    expected = "int" if "=" in override else "dyn"
    assert read.body[0].value.ty.name == expected
    assert dict(exports["consumer"]["Leaf"]["field_types"])["value"][0] == expected
    assert "value" not in exports["consumer"]["Middle"]["field_names"]
    assert "value" not in exports[names[-1]]["Base"]["field_names"]


def test_none_class_default_native_identity(tmp_path, pcc_runtime_archive, python_program_compiler):
    program = tmp_path / "defaults.py"
    program.write_text("""\
class Base:
    def __init__(self, **kw):
        self.__dict__.update(kw)

class Decision(Base):
    enabled = None

    def force(self, flag):
        if flag:
            self.enabled = True

    def select(self, fallback):
        assert self.enabled is getattr(self, "enabled")
        if self.enabled is None:
            self.enabled = fallback or 1
        return self.enabled

class Inherited:
    value = None

class Descendant(Inherited):
    def write(self, value: int):
        self.value = value

def run():
    item = Descendant()
    assert item.value is None and item.value is getattr(item, "value")
    assert "value" not in item.__dict__
    item.write(17)
    assert item.value == 17 and Inherited.value is Descendant.value is None
    del item.value
    assert item.value is None
    default = Decision()
    default.force(False)
    assert default.select(False) is not True
    print(Decision.enabled, type(default.enabled).__name__, default.enabled)
    explicit = Decision(enabled=False)
    assert explicit.select(True) is False
    explicit.force(True)
    print(explicit.select(False), default.select(True), Decision.enabled)

run()
""", encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(program)], capture_output=True, timeout=20)
    assert (expected.returncode, expected.stdout, expected.stderr) == (
        0, b"None int 1\nTrue 1 None\n".replace(b"\n", os.linesep.encode()), b"",
    )
    output = tmp_path / ("defaults.exe" if os.name == "nt" else "defaults")
    python_program_compiler(str(program), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(output)], capture_output=True, timeout=20,
                            env=dict(os.environ, PATH="/nonexistent", PCC_HOST_PYTHON="/nonexistent"))
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.stdout, b"")


_PROVIDER_SOURCE = '''
class Channel:
    def __init__(self, identifier: int):
        self.identifier = identifier

    def close(self) -> None:
        print("closed", self.identifier)

class Provider:
    def new_channel(self, identifier: int):
        return Channel(identifier)
'''

_CONSUMER_SOURCE = '''
from pcc import virtual_thread
from nullable_provider import Provider

class Owner:
    def __init__(self, disabled: bool):
        self.provider = None
        if not disabled:
            self.provider = Provider()
            try:
                if disabled:
                    raise ValueError("construction failed")
            except Exception:
                self.provider = None
                raise

    def accept(self, identifier: int, fail: bool) -> None:
        channel = None
        try:
            if self.provider is not None:
                channel = self.provider.new_channel(identifier)
            if fail:
                raise ValueError("after creation")
        except Exception:
            if channel is not None:
                virtual_thread.call(channel.close)
            print("failed", identifier)
            return
        if channel is not None:
            virtual_thread.call(channel.close)
        else:
            print("absent", identifier)

def main() -> None:
    Owner(False).accept(1, False)
    Owner(False).accept(2, True)
    Owner(True).accept(3, False)
    Owner(True).accept(4, True)

main()
'''


def test_nullable_imported_factory_cleanup_runs_natively(tmp_path, monkeypatch, threaded_pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python_multi

    # The threaded archive is admitted only for a threaded compilation.
    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    provider = tmp_path / "nullable_provider.py"
    consumer = tmp_path / "nullable_consumer.py"
    provider.write_text(textwrap.dedent(_PROVIDER_SOURCE).lstrip(), encoding="utf-8")
    consumer.write_text(textwrap.dedent(_CONSUMER_SOURCE).lstrip(), encoding="utf-8")
    executable = tmp_path / "nullable_factory"
    compile_python_multi(
        [str(consumer), str(provider)], str(executable),
        module_names=["nullable_consumer", "nullable_provider"],
        entry_module="nullable_consumer", backend="self",
        ir_scaffold_mode="on",
        runtime_archive=str(threaded_pcc_runtime_archive),
    )
    run = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
    assert run.returncode == 0, run.stderr
    assert run.stdout == "closed 1\nclosed 2\nfailed 2\nabsent 3\nfailed 4\n"


def test_shadowed_none_default_native_reads(tmp_path, pcc_runtime_archive, python_program_compiler):
    program = tmp_path / "shadowed.py"
    program.write_text("""\
class Base:
    value = None

class Middle(Base):
    pass

class Leaf(Middle):
    value = 4
    def set_value(self, n: int):
        self.value = n
    def read(self):
        return self.value

item = Leaf()
print(Base.value, Middle.value, Leaf.value, item.read(), item.value)
item.set_value(17)
print(Base.value, Middle.value, Leaf.value, item.read(), item.value)
""", encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(program)], capture_output=True, timeout=20)
    assert (expected.returncode, expected.stdout, expected.stderr) == (
        0, b"None None 4 4 4\nNone None 4 17 17\n".replace(b"\n", os.linesep.encode()), b"",
    )
    output = tmp_path / ("shadowed.exe" if os.name == "nt" else "shadowed")
    python_program_compiler(str(program), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(output)], capture_output=True, timeout=20,
                            env=dict(os.environ, PATH="/nonexistent", PCC_HOST_PYTHON="/nonexistent"))
    assert (result.returncode, result.stdout, result.stderr) == (0, expected.stdout, b"")
