"""Resolve typing aliases and protocol classes used as bases.

https://docs.python.org/3.15/reference/datamodel.html#resolving-mro-entries
"""

import pytest

from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.pipeline_import_scan import _iter_source_import_specs
from pcc.frontends.python.typing_values import VALUE_MODULES
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


SOURCE = """import typing as T
from typing import Sequence as Seq

K = T.TypeVar("K")

class Bag(T.MutableSet[K]):
    def __init__(self, values):
        self.items = dict.fromkeys(values)
    def __contains__(self, value):
        return value in self.items
    def __iter__(self):
        return iter(self.items)
    def __len__(self):
        return len(self.items)
    def add(self, value):
        self.items[value] = None
    def discard(self, value):
        self.items.pop(value, None)

class Steps(Seq):
    def __getitem__(self, i):
        return (5, 7, 7)[i]
    def __len__(self):
        return 3

class Raw(T.AbstractSet):
    pass

class Built(T.Set[int]):
    pass

def main():
    bag = Bag([1, 2, 2, 3])
    bag.remove(2)
    bag.add(5)
    print(list(bag), len(bag), bag.isdisjoint({2, 4}))
    print(Steps().index(7), Steps().count(7))
    print(Bag.__bases__[0] is T.get_origin(T.MutableSet), Bag.__bases__[1] is T.Generic)
    print(T.get_args(Bag.__orig_bases__[0])[0] is K)
    print(Steps.__bases__[0] is T.get_origin(Seq), Steps.__orig_bases__[0] is Seq)
    print(Raw.__bases__[0] is T.get_origin(T.AbstractSet), Built.__bases__[0] is set)
    print("collections" in globals())

main()

try:
    class Bad(T.MutableSet[int, str]):
        pass
except TypeError:
    print("wrong arity")
"""


PROTOCOL_MODULE_CLASSES = {
    "IO", "BinaryIO", "TextIO", "SupportsInt", "SupportsFloat", "SupportsAbs", "SupportsRound",
    "SupportsBytes", "SupportsIndex", "SupportsComplex",
}


SPECIAL_FORMS = {
    "Annotated", "ClassVar", "Final", "Literal", "LiteralString", "Never", "NoReturn", "NotRequired",
    "Optional", "ReadOnly", "Required", "Self", "TypeAlias", "TypeForm", "TypeGuard", "TypeIs",
}


def _base_provider(name):
    if name in SPECIAL_FORMS:
        return "_typing_forms"
    return "_typing_protocols" if name in PROTOCOL_MODULE_CLASSES else "_typing_aliases"


@pytest.mark.parametrize("name", sorted(
    {n for n, owner in VALUE_MODULES.items() if owner == "_typing_aliases"} | PROTOCOL_MODULE_CLASSES | SPECIAL_FORMS
))
def test_class_base_needs_the_same_provider_as_a_runtime_read(name):
    provider = _base_provider(name)
    for header, spelling in [("import typing as T", "T." + name), (f"from typing import {name} as A", "A")]:
        source = header + "\nclass C(" + spelling + "): pass\n"
        assert provider in _iter_source_import_specs(source, top_level_only=False)
        annotation = header + "\ndef f(x: " + spelling + "): pass\n"
        assert provider not in _iter_source_import_specs(annotation, top_level_only=False)


@pytest.mark.parametrize("header,base,name", [
    ("import typing as T", "T.MutableSet[int]", "MutableSet"),
    ("from typing import Sequence", "Sequence", "Sequence"),
    ("from typing import AbstractSet as Set", "Set", "AbstractSet"),
    ("from typing import SupportsInt as Base", "Base", "SupportsInt"),
    ("import typing as T", "T.SupportsAbs[int]", "SupportsAbs"),
    ("from typing import IO", "IO[str]", "IO"),
    ("import typing as T", "T.TextIO", "TextIO"),
    ("from typing import Final as Base", "Base", "Final"),
    ("import typing as T", "T.Literal[42]", "Literal"),
    ("import typing as T", "T.Annotated[int, 'unit']", "Annotated"),
])
def test_both_lifts_bind_the_alias_in_the_base(tmp_path, header, base, name):
    source = f"{header}\nclass Child({base}): pass\n"
    path = tmp_path / "child.py"
    path.write_text(source)
    for indices in [None, []]:
        _, exports, _ = build_closed_world_context([str(path)], ["child"], lift_indices=indices)
        info = exports["child"]["Child"]
        assert len(info["base_names"]) == 1
        owner = _base_provider(name)
        assert info["base_origins"] == ((info["base_names"][0], owner + "." + name),)


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_typing_alias_bases_without_a_collections_import(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(
        SOURCE, "[1, 3, 5] 3 True\n1 2\nTrue True\nTrue\nTrue True\nTrue True\nFalse\nwrong arity\n",
        tmp_path, python_program_compiler, mode, explicit_owned_runtime, capfd, provenance_probe="2",
    )
