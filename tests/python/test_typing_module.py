"""pcc/stdlib/typing.py names every object of typing and where it is."""
from __future__ import annotations

import ast
import typing
from pathlib import Path

from pcc.frontends.python import pipeline_dependency_closure
from pcc.frontends.python.typing_values import VALUE_MODULES

STDLIB = Path(__file__).resolve().parents[2] / "pcc" / "stdlib"


def _module():
    names = {"__name__": "typing"}
    exec((STDLIB / "typing.py").read_text(encoding="utf-8"), names)
    return names


def _definitions(module):
    """The names that ``module`` binds at its top."""
    found = set()
    for node in ast.parse((STDLIB / (module + ".py")).read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            found.add(node.name)
        elif isinstance(node, ast.Assign):
            found.update(target.id for target in node.targets if isinstance(target, ast.Name))
        elif isinstance(node, (ast.ImportFrom, ast.Import)):
            found.update(alias.asname or alias.name for alias in node.names)
    return found


def test_the_names_are_cpythons():
    module = _module()
    assert module["__all__"] == typing.__all__
    assert set(module["__all__"]) <= {name for names in module["_NAMES"].values() for name in names} | {"TYPE_CHECKING"}


def test_each_name_is_where_the_compiler_finds_it():
    owners = {name: owner for owner, names in _module()["_NAMES"].items() for name in names}
    assert {name: owners[name] for name in VALUE_MODULES} == VALUE_MODULES
    for owner, names in _module()["_NAMES"].items():
        assert set(names) <= _definitions(owner)


def test_the_link_rule_knows_every_module():
    module = _module()
    assert tuple(module["_NAMES"]) == pipeline_dependency_closure._TYPING_MODULES
    assert set(module["_NAMES"]) == {path.stem for path in STDLIB.glob("_typing*.py")}
