"""Annotations of an installed package, and with PCC_ANNOTATIONS=hints those of a whole program, compare no value.

CPython is the reference: it runs every function with the object that the caller passed.
"""
import pytest

from tests.python.program_comparison import assert_same_as_cpython

PACKAGE = """
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


def joined(parts: list, sep: str = ",") -> tuple[str, dict]:
    lines = []
    for part in parts:
        lines.append(str(part))
    return sep.join(lines), {"n": len(parts)}


def size(text: str) -> int:
    return len(text)


def double(value: int) -> int:
    return value * 2


def half(value: float) -> float:
    return value / 2


def keep(value: float) -> float:
    return value


def second(pair: tuple) -> str:
    return pair[1]


def count(table: Dict[str, int], key: str) -> int:
    table[key] = table.get(key, 0) + 1
    return table[key]


def text(value: bytes) -> bytes:
    return value


@dataclass
class Row:
    number: int
    share: float = 0
    names: List[str] = field(default_factory=tuple)
    flag: bool = None

    def total(self) -> float:
        return self.number + self.share


class Box:
    limit: int = 10
    label: str

    def __init__(self, size: int, label: str) -> None:
        self.size: int = size
        self.label = label
        self.parts: list[int] = ()

    def grow(self, by: int) -> "Box":
        self.size += by
        self.parts = self.parts + (by,)
        return self


def longest(words: set[str], limit: Optional[int] = None) -> str:
    best: str = None
    for word in words:
        if best is None or len(word) > len(best):
            best = word
    return best if limit is None else best[:limit]
"""

MAIN = """
import given
from given import Box, Row, count, double, half, joined, keep, longest, second, size, text

print(joined((1, 2, 3)), joined({"a": 1}), joined("xyz", sep="-"))
print(size([1, 2]), size({"k": 1}), double(2.5), double("ab"), double([1]))
print(half(3), keep(7), type(keep(7)).__name__, keep("x"), text("not bytes"))
print(second([1, 2]), second("ab"), second({1: "one"}))


class Counting:
    def __init__(self):
        self.seen = []

    def get(self, key, default):
        self.seen.append(key)
        return default

    def __setitem__(self, key, value):
        self.value = value

    def __getitem__(self, key):
        return self.value


table = Counting()
print(count(table, "a"), table.seen, count({"b": 4}, "b"))
row = Row("1", "2", flag=3)
print(row, row.total(), Row(1.5, 2).total(), Row(1).names)
box = Box(1.5, None).grow(2)
print(box.size, box.label, box.parts, Box.limit, given.Box("a", 1).grow.__name__)
Box.limit = "none"
print(Box.limit, longest(["a", "bcd", "ef"]), longest(("a", "bcd"), 2), longest([]))
print(given.double.__annotations__ if hasattr(given.double, "__annotations__") else None)
"""

OWN = """
def joined(parts: list) -> str:
    return "+".join(parts)


print(joined(("a", "b")))
"""

WRITTEN_FOR_PCC = """
from pcc import i64


def joined(parts: list) -> str:
    return "+".join(parts)


def twice(x: i64) -> i64:
    return x * 2
"""

COMPILERS = pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)


@COMPILERS
def test_an_installed_package_gets_the_objects_that_it_is_given(
        tmp_path, monkeypatch, python_program_compiler, pcc_runtime_archive):
    site = tmp_path / "site"
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
    assert_same_as_cpython(
        tmp_path, {"site/given/__init__.py": PACKAGE, "main.py": MAIN}, python_program_compiler, pcc_runtime_archive,
        {"PYTHONPATH": str(site)})


@COMPILERS
def test_a_program_can_take_its_own_annotations_as_hints(
        tmp_path, monkeypatch, python_program_compiler, pcc_runtime_archive):
    monkeypatch.setenv("PCC_ANNOTATIONS", "hints")
    assert_same_as_cpython(
        tmp_path, {"given.py": PACKAGE, "main.py": MAIN}, python_program_compiler, pcc_runtime_archive)


def _contract_error(tmp_path, compiler, archive):
    import subprocess

    compiler(str(tmp_path / "main.py"), str(tmp_path / "main"), backend="self", runtime_archive=str(archive))
    ran = subprocess.run([str(tmp_path / "main")], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 1
    return ran.stderr.splitlines()[-1]


@COMPILERS
def test_other_annotations_stay_contracts(tmp_path, monkeypatch, python_program_compiler, pcc_runtime_archive):
    """The user's own code, a package that imports pcc, and any package if the program asks for it."""
    message = "TypeError: joined() argument 'parts' must be list, not tuple"
    (tmp_path / "pyproject.toml").write_text("")
    (tmp_path / "main.py").write_text(OWN)
    assert _contract_error(tmp_path, python_program_compiler, pcc_runtime_archive) == message

    site = tmp_path / "site"
    site.mkdir()
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
    (site / "fast.py").write_text(WRITTEN_FOR_PCC)
    (tmp_path / "main.py").write_text("from fast import joined\n\njoined((1, 2))\n")
    assert _contract_error(tmp_path, python_program_compiler, pcc_runtime_archive) == message

    (site / "plain.py").write_text(OWN.replace("print(", "None and ("))
    (tmp_path / "main.py").write_text("from plain import joined\n\njoined((1, 2))\n")
    monkeypatch.setenv("PCC_ANNOTATIONS", "contracts")
    assert _contract_error(tmp_path, python_program_compiler, pcc_runtime_archive) == message


def test_an_unknown_setting_is_an_error(tmp_path, monkeypatch):
    from pcc.frontends.python.program_annotations import annotations_are_hints

    monkeypatch.setenv("PCC_ANNOTATIONS", "hint")
    with pytest.raises(ValueError, match="PCC_ANNOTATIONS is hints or contracts, not hint"):
        annotations_are_hints("main", str(tmp_path / "main.py"))
