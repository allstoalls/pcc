"""A small int is its own ``int()``, and unboxing one releases nothing."""

import os
from pathlib import Path
import re
import subprocess
import sys

from tests.python.test_explicit_machine_arithmetic_boundaries import _function, _pipeline_ir

ROOT = Path(__file__).resolve().parents[2]

SOURCE = '''from pcc import i64
class Cell:
    def __init__(self, size: int) -> None:
        self.size: int = size
    def twice(self) -> int:
        size: i64 = i64(self.size)
        return int(size * 2)
    def pick(self, items: list):
        return items[self.size]
def exact(value: int) -> int:
    answer = int(value)
    return answer
def scaled(value: int) -> int:
    return int(i64(value) * 4)
'''

PROGRAM = SOURCE + '''
class Named(int):
    pass
class Loud(int):
    def __int__(self):
        print("asked")
        return 5
def main():
    big = 1 << 61
    for value in (0, 1, -1, 41, big, -big, (1 << 62) - 1, 1 << 62, -(1 << 62), -(1 << 62) - 1):
        print(exact(value), exact(value) is value, type(exact(value)).__name__)
    for value in (True, False, Named(7), Named(1 << 62), Named(1 << 70), Loud(9), 1 << 70):
        answer = exact(value)
        print(answer, type(answer).__name__)
    for value in (0, -3, 1 << 40, Named(11), True):
        print(scaled(value))
    for size in (0, 2, -1, True, Named(1)):
        cell = Cell(size)
        print(cell.pick(["a", "b", "c"]), cell.size)
    try:
        Cell(1 << 62).pick(["a"])
    except IndexError as error:
        print(error)
    for size in (0, 5, -5, 1 << 40, Named(3)):
        cell = Cell(size)
        print(cell.twice(), cell.size)
    total = 0
    cell = Cell(Named(1))
    for turn in range(3000):
        total += cell.pick([turn, 1])
        total += exact(1 << 63) - (1 << 63)
    print(total)
main()
'''


def _blocks(text):
    """The instructions of each block by its label."""
    blocks, label = {}, ""
    for line in text.splitlines():
        found = re.fullmatch(r'"?([\w.$]+)"?:', line)
        if found:
            label = found[1]
        blocks.setdefault(label, []).append(line)
    return blocks


def test_only_an_object_is_converted_and_released(tmp_path, monkeypatch):
    text = _pipeline_ir(tmp_path, monkeypatch, SOURCE)
    body = _blocks(_function(text, "exact"))
    asking = [label for label, lines in body.items() if any("@py_obj_as_int_object(" in line for line in lines)]
    assert len(asking) == 1 and asking[0].startswith("int.exact.convert")
    assert any(re.search(rf"br i1 %int\.exact\.tagged[\w.]*, label %int\.exact\.done[\w.]*, label %{re.escape(asking[0])}", line)
               for lines in body.values() for line in lines)
    for name in ("Cell_twice", "Cell_pick"):
        body = _blocks(_function(text, name))
        after = [lines for label, lines in body.items() if label.startswith("m.int.unbox.join")]
        slow = [lines for label, lines in body.items() if label.startswith("m.int.unbox.slow")]
        assert after and all("pcc_gc_release" not in line for lines in after for line in lines[:3])
        assert any("pcc_gc_release" in line for lines in slow for line in lines)


def test_the_answers_are_those_of_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source, program = tmp_path / "small.py", tmp_path / "small"
    source.write_text(PROGRAM)
    python_program_compiler(str(source), str(program), backend="self", ir_scaffold_mode="on",
                            runtime_archive=str(pcc_runtime_archive))
    environment = dict(os.environ, PYTHONPATH=str(ROOT))
    expected, answered = (
        subprocess.run(command, capture_output=True, text=True, timeout=120, env=environment)
        for command in ([sys.executable, str(source)], [str(program)]))
    assert (answered.returncode, answered.stdout, answered.stderr) == (0, expected.stdout, "")
    assert expected.returncode == 0, expected.stderr
