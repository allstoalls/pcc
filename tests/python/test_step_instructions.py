"""scripts/step_instructions.py counts the instructions of one round of a loop."""

from __future__ import annotations

import platform
import subprocess
import sys

import pytest

from scripts import step_instructions


def test_rounds_go_from_one_call_to_the_next():
    assert step_instructions.rounds([9, 1, 2, 3, 1, 2, 1, 5], 1) == [[1, 2, 3], [1, 2]]
    assert step_instructions.rounds([1, 2], 1) == []


@pytest.mark.skipif(sys.platform != "darwin" or platform.machine() != "arm64", reason="steps through the debug registers of macOS on arm64")
def test_a_loop_is_counted_by_function(tmp_path, capsys):
    source, program, listing = tmp_path / "loop.c", tmp_path / "loop", tmp_path / "listing"
    source.write_text("""
__attribute__((naked, noinline)) int three(int i) { __asm__("add w0, w0, #1\\n add w0, w0, #2\\n ret"); }
int main(void) { volatile int sum = 0; for (;;) sum = three(sum); }
""")
    subprocess.run(["cc", "-O1", "-o", str(program), str(source)], check=True)
    assert step_instructions.main([str(program), "three", "--count", "300", "--wait", "0.2", "--listing", str(listing)]) == 0
    first, *functions = capsys.readouterr().out.splitlines()
    counts = {name: int(number) for number, name in map(str.split, functions)}
    assert counts["_three"] == 3 and set(counts) == {"_three", "_main"}
    assert first.startswith(f"{3 + counts['_main']} instructions in a round")
    lines = listing.read_text().splitlines()
    assert lines[0] == "_three" and [line.split()[1] for line in lines[1:4]] == ["add", "add", "ret"]
