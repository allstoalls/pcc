"""An attribute assigned somewhere does not end direct calls of the methods
that happen to have its name."""
from __future__ import annotations

import re
import subprocess
import sys

import pytest


SHAPES = '''
class Tree:
    def __init__(self) -> None:
        self.total: int = 7

    def size(self, extra: int) -> int:
        return self.total + extra

    def area(self) -> float:
        return self.total * 0.5

    def full(self) -> bool:
        return self.total > 100

    def title(self) -> str:
        return "tree"

    def clear(self) -> None:
        self.total = 0

    def both(self) -> int:
        return self.size(1) + self.size(2)


class Leaf(Tree):
    def title(self) -> str:
        return "leaf"


class Node:
    def __init__(self, count: int) -> None:
        self.size: int = count
'''

ASSIGN = '''
def assign(node):
    node.size = 3
    node.area = 1.5
    node.full = "yes"
    node.title = "node"
    node.clear = None
'''

MAIN = '''
def show(tree: Tree) -> None:
    print(tree.size(1), tree.area(), tree.full(), tree.title(), tree.both())
    wide = tree.area() + 1
    double = tree.size(2) * 2
    if tree.full():
        print("full")
    if not tree.full():
        print("not full")
    print(wide, double, [tree.size(i) for i in range(3)], f"{tree.area():.3f}")


def main() -> None:
    node = Node(5)
    assign(node)
    print(node.size, node.area, node.full, node.title, node.clear)
    for _ in range(2):
        show(Tree())
        show(Leaf())
    tree = Tree()
    tree.size = lambda extra: "own" + str(extra)
    tree.area = lambda: "wide"
    tree.full = lambda: ""
    tree.title = lambda: 5
    print(tree.size(1), tree.area(), tree.full(), tree.title())
    if not tree.full():
        print("not full")
    other = Tree()
    Tree.size = lambda self, extra: 1000 + extra
    Tree.area = lambda self: 9.25
    show(other)
    other.clear()
    print(other.total)
    del Tree.title
    try:
        show(other)
    except AttributeError as error:
        print(error)
    show(Leaf())
    for wrong in (None, 5, node):
        try:
            show(wrong)
        except (AttributeError, TypeError) as error:
            print(type(error).__name__, error)


if __name__ == "__main__":
    main()
'''

RECORDS = '''
def valueclass(cls):
    return cls


@valueclass
class Pair:
    first: int
    second: int


class Spans:
    def __init__(self) -> None:
        self.total: int = 0

    def length(self, pair: Pair) -> int:
        return pair.first

    def add(self, pair: Pair) -> None:
        self.total += pair.second
'''

RECORDS_MAIN = '''
class Info:
    pass


def total(spans: Spans, rounds: int) -> object:
    result = 0
    for i in range(rounds):
        result += spans.length(Pair(i, 2))
        spans.add(Pair(i, 2))
    return result


def main() -> None:
    info = Info()
    info.length = 3
    info.add = 4
    spans = Spans()
    print(total(spans, 5), total(spans, 5), spans.total)
    spans.length = lambda pair: 1000 + pair.first
    print(total(spans, 5), info.length, info.add)


if __name__ == "__main__":
    main()
'''


def _write(tmp_path, layout, provider, names, main):
    program = tmp_path / "program.py"
    if layout == "one":
        program.write_text(provider + main)
        return [program], ["program"]
    source = tmp_path / "provider.py"
    source.write_text(provider)
    program.write_text(f"from provider import {names}\n" + main)
    return [source, program], ["provider", "program"]


def _emit(paths, names, module):
    from pcc.frontends.python.pipeline import compile_contextual_per_module_fallback_counts

    out = paths[0].parent / "ir"
    out.mkdir()
    counts = compile_contextual_per_module_fallback_counts(
        [str(path) for path in paths], names, {module}, ir_scaffold_mode="on",
        emit_ir_dir=str(out), entry_module="program",
    )
    assert counts == {module: 0}
    return (out / (module + ".ll")).read_text()


def _calls(ir_text, function):
    body = re.search(r"^define [^\n]*@" + function + r"\(.*?^}", ir_text, re.M | re.S)
    assert body is not None, function
    return re.findall(r"\bcall [^\n]*?@([\w.]+)\(", body.group(0))


@pytest.mark.parametrize("layout", ("one", "two"))
def test_only_assigned_names_keep_a_direct_arm(tmp_path, monkeypatch, layout):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    paths, names = _write(tmp_path, layout, SHAPES + ASSIGN, "Leaf, Node, Tree, assign", MAIN)
    ir_text = _emit(paths, names, "program")
    owner = "program" if layout == "one" else "provider"
    calls = _calls(ir_text, "user_program_show")
    for method in ("size", "area", "full"):
        assert f"user_{owner}_Tree_{method}" in calls, method
    # Leaf has its own title, so a Tree may well not have Tree's.
    assert f"user_{owner}_Tree_title" not in calls
    if layout == "one":
        # Lowering fixed the class of self, but not its live method.
        both = _calls(ir_text, "user_program_Tree_both")
        assert both.count("py_obj_method_has_native_entry") == 2
        assert both.count("user_program_Tree_size") == 2


def test_a_method_that_its_own_class_hides_stays_dynamic(tmp_path, monkeypatch):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    program = tmp_path / "program.py"
    program.write_text('''
class Cell:
    def __init__(self) -> None:
        self.value = lambda: 5

    def value(self) -> int:
        return 1


def read(cell: Cell):
    return cell.value()


print(read(Cell()))
''')
    calls = _calls(_emit([program], ["program"], "program"), "user_program_read")
    assert "user_program_Cell_value" not in calls


@pytest.mark.parametrize("layout", ("one", "two"))
def test_value_records_reach_the_method_unboxed(tmp_path, monkeypatch, layout):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    from tests.python.guarded_call_ir import hot_dynamic_calls

    paths, names = _write(tmp_path, layout, RECORDS, "Pair, Spans", RECORDS_MAIN)
    ir_text = _emit(paths, names, "program")
    owner = "program" if layout == "one" else "provider"
    calls = _calls(ir_text, "user_program_total")
    assert f"user_{owner}_Spans_length" in calls and f"user_{owner}_Spans_add" in calls
    assert hot_dynamic_calls(ir_text, "user_program_total") == []


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("one", "two"))
@pytest.mark.parametrize("program", ("shapes", "records"))
def test_calls_follow_the_live_method(tmp_path, threaded_pcc_runtime_archive, program, layout):
    from pcc.frontends.python.pipeline import compile_python_multi

    if program == "shapes":
        paths, names = _write(tmp_path, layout, SHAPES + ASSIGN, "Leaf, Node, Tree, assign", MAIN)
    else:
        paths, names = _write(tmp_path, layout, RECORDS, "Pair, Spans", RECORDS_MAIN)
    executable = tmp_path / "program"
    compile_python_multi(
        [str(path) for path in paths], str(executable), module_names=names, entry_module="program",
        runtime_archive=str(threaded_pcc_runtime_archive),
    )
    source = str(paths[-1])
    if program == "records":
        # The host needs constructors; pcc makes them from the annotations.
        text = paths[0].read_text().replace(
            "    return cls\n", "    import dataclasses\n    return dataclasses.dataclass(frozen=True)(cls)\n", 1)
        host = tmp_path / "host"
        host.mkdir()
        for path in paths:
            (host / path.name).write_text(text if path == paths[0] else path.read_text())
        source = str(host / "program.py")
    expected = subprocess.run([sys.executable, source], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    native = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
    assert (native.returncode, native.stdout) == (0, expected.stdout), native.stderr
