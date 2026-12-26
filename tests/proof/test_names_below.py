"""The names below each linked package: the table against the scan."""

from __future__ import annotations

import ast
from itertools import product
from pathlib import Path

import pytest

import pcc
from pcc.proof.session import CheckError, Session

IMP = Path(pcc.__file__).parent / "stdlib" / "_imp.py"

CLAIM = '''
from pcc.proof.lists import append, kept, mapped
from pcc.proof.names_below import filled, table_has_the_scan
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Fn, Nat, Type


def claim[N: Type, A: Type](names: list[N], package: Fn[N, Nat], last: Fn[N, A], p: Nat) -> Eq[
    filled(names, package, last, lambda _: [])(p), mapped(kept(names, lambda name: package(name) == p), last)
]:
    return table_has_the_scan(names, package, last, p)
'''


def source_function(name):
    for node in ast.parse(IMP.read_text("utf-8")).body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(name)


def names_below():
    space = {}
    exec(compile(ast.Module([source_function("_names_below")], []), str(IMP), "exec"), space)
    return space["_names_below"]


def scan(names, package):
    """What _submodules did before it had the table."""
    below = package + "."
    rests = [name[len(below):] for name in names if name.startswith(below)]
    return [rest for rest in rests if "." not in rest]


def test_the_theorem_says_that_the_table_has_the_scan():
    Session()._check_source("<claim>", "claim", CLAIM)


def test_a_table_that_puts_new_names_first_has_no_proof():
    proof = Path(pcc.__file__).parent / "proof" / "names_below.py"
    text = proof.read_text("utf-8")
    right = "append(table(p), [last]) if package == p"
    assert text.count(right) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<first>", "first", text.replace(right, "append([last], table(p)) if package == p"))


def test_the_loop_is_the_one_of_the_proof():
    loop = next(node for node in source_function("_names_below").body if isinstance(node, ast.For))
    assert [ast.unparse(line) for line in loop.body] == [
        "package, _, last = name.rpartition('.')",
        "if package in below:\n    below[package].append(last)\nelse:\n    below[package] = [last]",
    ]


def test_the_last_dot_tells_the_package_as_the_scan_did():
    """Every name of up to five letters from "a", "b" and ".", and each as a package."""
    names = ["".join(letters) for size in range(1, 6) for letters in product("ab.", repeat=size)]
    names = [name for name in names if not name.startswith(".")]
    below = names_below()(names)
    for package in names:
        assert below.get(package, []) == scan(names, package), package
    assert "" not in below
