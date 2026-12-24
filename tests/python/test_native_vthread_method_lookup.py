"""A method that waits is suspended even where only the live lookup finds it."""

import subprocess
import textwrap

import pytest

SHAPES = """
    class Base:
        def __init__(self):
            self.log = []

        def size(self):
            return 3


    Alias = Base
"""

# Worker's base is a value of another module, and Loud replaces a method.
PROGRAM = """
    import shapes
    import pcc.virtual_thread as vt


    class Worker(shapes.Alias):
        def wait(self, number: int, *, extra: int = 0) -> int:
            vt.sleep_current(1)
            return number + extra

        def fails(self):
            vt.sleep_current(1)
            raise ValueError("in the method")

        def text(self, *parts):
            vt.yield_now()
            return "-".join(parts)

        def work(self):
            total = 0
            for number in range(self.size()):
                total += self.wait(number, extra=1) * 2
            self.log.append(total)
            self.wait(1)
            try:
                self.fails()
            except ValueError as error:
                self.log.append(str(error))
            finally:
                self.log.append(self.wait(self.wait(4)) + self.wait(number=5))
            words = ("a", "b")
            self.log.append([self.text(*words), self.text("c") + "!"])
            return self.log


    class Loud(Worker):
        def text(self, *parts):
            vt.sleep_current(1)
            return "+".join(parts).upper()


    def run(worker):
        return vt.call(worker.work)


    def run_annotated(worker: Worker):
        return worker.work()


    with vt.scope() as scope:
        tasks = [scope.spawn(run, Worker()), scope.spawn(run, Loud()),
                 scope.spawn(run_annotated, Loud())]
    for task in tasks:
        print(task.result())
"""

EXPECTED = """\
[12, 'in the method', 9, ['a-b', 'c!']]
[12, 'in the method', 9, ['A+B', 'C!']]
[12, 'in the method', 9, ['A+B', 'C!']]
"""


@pytest.mark.integration
def test_method_found_at_run_time_can_wait(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    (tmp_path / "shapes.py").write_text(textwrap.dedent(SHAPES), encoding="utf-8")
    main = tmp_path / "program.py"
    main.write_text(textwrap.dedent(PROGRAM), encoding="utf-8")
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / "program.bin"
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stdout, run.stderr) == (0, EXPECTED, "")
