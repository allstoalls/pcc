"""Compiled root handoffs transfer through counted slots without pin or graph-lock calls."""
from __future__ import annotations

from pathlib import Path
import re


from pcc.frontends.python.pipeline import compile_python


ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "pcc" / "runtime" / "py"
LOCKED_BARRIER = re.compile(
    r"pcc_py_gc_minor_graph_lock\(\)\n\s+pcc_gc_note_slot_write_barrier\(null\(\), [^\n]+\)\n"
    r"\s+pcc_py_gc_minor_graph_unlock\(\)"
)


def test_no_runtime_module_barriers_a_root_slot_under_the_graph_lock_itself():
    found = []
    for path in sorted(RUNTIME.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for match in LOCKED_BARRIER.finditer(text):
            found.append((path.name, text[:match.start()].count("\n") + 1))
    assert found == []


SOURCE = '''
def join(left, right):
    return left + right


def main():
    print(join("a", "b"), join([1], [2]))


main()
'''


def _blocks(body):
    blocks, label = {}, None
    for line in body.splitlines():
        match = re.match(r"^([\w.$-]+):", line)
        if match:
            label = match[1]
            blocks[label] = []
        elif label is not None and line.strip():
            blocks[label].append(line.strip())
    return blocks


def test_compiled_root_handoffs_take_no_graph_lock(tmp_path):
    """One collector (item 2 (d)): compiled code no longer pins a heap
    return, a yielded value, a valueclass payload root or an extern argument
    root before its take, so it takes no graph lock and reads no container
    mode for one."""
    source = tmp_path / "root_pins.py"
    source.write_text(SOURCE, encoding="utf-8")
    output = tmp_path / "root_pins.ll"
    compile_python(str(source), str(output), backend="self",
                   ir_scaffold_mode="on", emit_llvm_only=True)
    text = output.read_text(encoding="utf-8")
    bodies = {m.group(1): m.group(0)
              for m in re.finditer(r"^define [^\n]*@(user_root_pins_\w+)\(.*?^}", text, re.M | re.S)}
    # join's heap result of a dynamic binary operation still hands off.
    assert "user_root_pins_join" in bodies, sorted(bodies)
    assert "@pcc_gc_take_slot(" in bodies["user_root_pins_join"]
    for name, body in bodies.items():
        assert "gc.root.pin.lock" not in body, name
        assert "@pcc_gc_list_container_mode" not in body, name
