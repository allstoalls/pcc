"""A successful terminal join reads a final result without registering a waiter."""
import ast
from pathlib import Path
import subprocess
import textwrap

import pytest


RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_virtual_thread_runtime.py"


def _probe(current, events):
    def acquire(task, offset, order):
        assert order == "acquire"
        events.append((task is current, offset))
        return task[offset]

    def load(task, offset):
        if offset == 80:
            assert (False, 32) in events
        return task[offset]

    ns = {
        "atomic_load_i64": acquire,
        "ptr_is_null": lambda p: p is None,
        "ptr_eq": lambda a, b: a is b,
        "is_tagged_int": lambda p: type(p) is int,
        "global_load_ptr": lambda key: current,
        "load_i64": load, "load_i32": load, "load_ptr": load,
        "pcc_gc_load_ptr": load, "ptr_add": lambda task, offset: offset,
        "PY_TYPE_VIRTUAL_THREAD": 113,
    }
    node = next(n for n in ast.parse(RUNTIME.read_text()).body
                if isinstance(n, ast.FunctionDef) and n.name == "py_virtual_thread_join_ready")
    node.decorator_list = []
    exec(compile(ast.Module([node], []), str(RUNTIME), "exec"), ns)
    return ns[node.name]


def test_ready_join_is_observational_and_requires_a_returned_target():
    current = {8: 113, 32: 2, 40: 2, 104: None, 112: None, 120: 0}
    target = {8: 113, 32: 4, 80: 1}
    events = []
    probe = _probe(current, events)
    before = current.copy(), target.copy()
    assert probe(current, target) == probe(current, target) == 1
    assert (current, target) == before
    assert probe(current.copy(), target) == 0
    for bad in (current, None, 7, {8: 42}):
        assert probe(current, bad) == 0
    for state in range(4):
        assert probe(current, {8: 113, 32: state}) == 0
    for outcome in (0, 2, 3):
        assert probe(current, {8: 113, 32: 4, 80: outcome}) == 0
    for field, bad in ((32, 3), (40, 1), (104, object()), (112, target), (120, 4)):
        current[field] = bad
        assert probe(current, target) == 0
        current.update(before[0])


@pytest.mark.integration
def test_repeated_terminal_join_preserves_identity_and_failure(
    tmp_path, python_program_compiler, pcc_runtime_archive,
):
    source = tmp_path / "join.py"
    source.write_text(textwrap.dedent("""\
        import gc
        import pcc.virtual_thread as vt

        def make():
            return [41]

        def fail():
            raise ValueError("child")

        def read(done, failed):
            first = vt.join(done)
            gc.collect()
            second = vt.join(done)
            if first is not second or first is not vt.result(done):
                return -1
            try:
                vt.join(failed)
            except ValueError:
                return vt.join(done)[0] + 1
            return -2

        def main():
            done = vt.spawn(make)
            failed = vt.spawn(fail)
            vt.run(1, 16)
            one = vt.spawn(read, done, failed)
            two = vt.spawn(read, done, failed)
            vt.run(2, 64)
            print(vt.result(one), vt.result(two))

        if __name__ == "__main__":
            main()
    """))
    exe = tmp_path / "join.out"
    python_program_compiler(str(source), str(exe), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert (result.returncode, result.stdout.strip()) == (0, "42 42"), result.stderr
