"""Windows nt.environ semantics over a synthetic owned snapshot.

Exercise the real module binding and importlib decision, never the machine's
environment. Windows Stage1's ordinary compile canary is the native gate.
"""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest


STDLIB = Path(__file__).resolve().parents[2] / "pcc" / "stdlib"


def _project(body, name, namespace):
    exec(compile(ast.Module(body=body, type_ignores=[]), name, "exec"), namespace)


def _load_nt(snapshot, pending=lambda: False):
    namespace = {
        "_environ_snapshot": snapshot,
        "_error_pending": pending,
        "ptr_is_null": lambda result: result is None,
    }
    tree = ast.parse((STDLIB / "nt.py").read_text(encoding="utf-8"))
    declaration = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id == "_environ_snapshot"
                               for target in node.targets))
    expected = ast.parse('extern("py_os_environ_snapshot", (), c_obj)', mode="eval").body
    assert ast.dump(declaration) == ast.dump(expected)
    selected = [node for node in tree.body if
                (isinstance(node, ast.FunctionDef) and node.name == "_create_environ") or
                (isinstance(node, ast.Assign) and
                 any(isinstance(target, ast.Name) and target.id == "environ" for target in node.targets))]
    assert len(selected) == 2
    _project(selected, "<nt-environ>", namespace)
    return SimpleNamespace(environ=namespace["environ"], fresh=namespace["_create_environ"])


def _relaxes_case(module, ignore_environment):
    tree = ast.parse((STDLIB / "importlib" / "_bootstrap_external.py").read_text(encoding="utf-8"))
    constants = {"_CASE_INSENSITIVE_PLATFORMS_STR_KEY", "_CASE_INSENSITIVE_PLATFORMS_BYTES_KEY",
                 "_CASE_INSENSITIVE_PLATFORMS"}
    nodes = [node for node in tree.body if
             (isinstance(node, ast.FunctionDef) and node.name == "_make_relax_case") or
             (isinstance(node, ast.Assign) and
              any(isinstance(target, ast.Name) and target.id in constants for target in node.targets))]
    namespace = {"sys": SimpleNamespace(platform="win32", flags=SimpleNamespace(
        ignore_environment=ignore_environment)), "_os": module}
    _project(nodes, "<frozen-importlib-external>", namespace)
    return namespace["_make_relax_case"]()()


def test_nt_module_retains_snapshot_but_create_environ_is_fresh():
    backing = {"PCC_MiXeD": "雪=🐍", "PCC_EMPTY": "", "": "C:=C:\\work"}
    calls = []
    def snapshot():
        calls.append(1)
        return backing.copy()
    nt = _load_nt(snapshot)
    first = nt.environ
    assert type(first) is dict and first == {"PCC_MiXeD": "雪=🐍", "PCC_EMPTY": ""}
    assert nt.environ is first and len(calls) == 1
    backing["PCC_EMPTY"] = "later"
    first["private-edit"] = "not in the process"
    fresh = nt.fresh()
    assert type(fresh) is dict and fresh is not first
    assert fresh == {"PCC_MiXeD": "雪=🐍", "PCC_EMPTY": "later"}
    assert first["PCC_EMPTY"] == "" and nt.environ is first and len(calls) == 2
    assert "" in backing


@pytest.mark.parametrize(("backing", "ignore", "expected"), (
    ({}, False, False),
    ({"PYTHONCASEOK": ""}, False, True),
    ({"PYTHONCASEOK": "0"}, False, True),
    ({"pythoncaseok": "1"}, False, False),
    ({"PYTHONCASEOK": "1"}, True, False),
))
def test_real_windows_importlib_relax_case(backing, ignore, expected):
    assert _relaxes_case(_load_nt(backing.copy), ignore) is expected


def test_null_snapshot_is_not_published_as_an_empty_dictionary():
    with pytest.raises(MemoryError):
        _load_nt(lambda: None)


def test_pending_error_is_not_replaced_with_empty_or_memory_error():
    error = LookupError("synthetic provider error")
    try:
        raise error
    except LookupError:
        with pytest.raises(LookupError) as caught:
            _load_nt(lambda: None, pending=lambda: True)
    assert caught.value is error


@pytest.mark.parametrize("exports", ([], ["environ"]))
def test_public_os_exports_environ_once_even_if_nt_exported_it(exports):
    tree = ast.parse((STDLIB / "os.py").read_text(encoding="utf-8"))
    index = next(i for i, n in enumerate(tree.body) if isinstance(n, ast.Assign) and
                 any(isinstance(t, ast.Name) and t.id == "environ" for t in n.targets))
    view = object()
    ns = {"_Environ": lambda: view, "__all__": exports.copy()}
    _project(tree.body[index:index + 2], "<os-environ-export>", ns)
    assert ns["environ"] is view and ns["__all__"].count("environ") == 1
