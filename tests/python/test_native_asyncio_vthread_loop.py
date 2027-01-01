"""``loop_factory=vt.event_loop`` runs an asyncio event loop in a virtual thread."""

import subprocess
import textwrap
from dataclasses import fields, is_dataclass
from pathlib import Path

import pytest

import pcc.virtual_thread as vt
from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.py_lift import parse_and_lift

HERE = Path(__file__).parent

# CPython has no virtual threads, so the output is written down here.
EXPECTED = """\
-- plain
timer
called ['a', 'b']
4 True True
result
timer
called ['a', 'b']
4 False True
result in the default loop None
-- errors
finally
raised from main
timeout
cancelled ('reason',)
1
generator closed
cleaned
exit 3
asyncio.run() cannot be called from a running event loop
-- one_carrier
[None, None, None, None]
{'first': 3, 'second': 3, 'plain': 3, 'other': 3}
True
-- tcp
[b'eno', b'owt']
-- functions
200 ('nap', 'main') True
('keyword', 'main')
('nap', 'unset')
KeyError 'in the function'
main
['42', '42', '8', '8', 'called', 'called', 'no answer', 'no answer']
-- runner
['unset+', 'unset++', False, 'Runner is closed']
['unset+', 'unset++', False, 'Runner is closed']
-- by_hand
['value', True]
-- cancellation
['started', 'task cleaned', 'run ended', True]
-- signals
handled True
interrupted
KeyboardInterrupt
True
"""


def _calls(source):
    """The names of the functions that a lowered program calls, in order."""
    names = []

    def visit(node):
        if isinstance(node, (tuple, list)):
            for item in node:
                visit(item)
        elif is_dataclass(node):
            if isinstance(node, pa.Call):
                function = node.func
                names.append(function.ident if isinstance(function, pa.Name) else function.name)
            for field in fields(node):
                if field.name not in ("span", "ty"):
                    visit(getattr(node, field.name))

    visit(parse_and_lift(textwrap.dedent(source), "program.py", "program").body)
    return names


def test_run_with_the_loop_can_wait():
    assert _calls("""
        import asyncio
        import pcc.virtual_thread as vt
        from pcc.virtual_thread import event_loop as loops

        def first():
            asyncio.run(main(), loop_factory=vt.event_loop)

        def second():
            asyncio.run(main(), loop_factory=loops)

        def third():
            with asyncio.Runner(loop_factory=vt.event_loop) as runner:
                runner.run(main())
    """) == ["__pcc_loop$call", "main", "__pcc_loop$call", "main",
             "Runner", "__enter__", "__pcc_loop$call", "main", "__pcc_loop$call"]


def test_result_waits_only_beside_run_coroutine_threadsafe():
    assert _calls("""
        import asyncio
        import pcc.virtual_thread as vt
        from asyncio import run_coroutine_threadsafe

        def asks(loop):
            run_coroutine_threadsafe(answer(), loop).result(5)

        def other(future):
            future.result()

        def factory():
            return vt.event_loop
    """) == ["__pcc_loop$call", "run_coroutine_threadsafe", "answer", "result"]


@pytest.mark.parametrize("source", [
    # The ordinary loop.
    """
        import asyncio
        import pcc.virtual_thread as vt

        def runs():
            asyncio.run(main())
    """,
    # Another vt.
    """
        import asyncio
        import pcc.virtual_thread as vt

        def runs(vt):
            asyncio.run(main(), loop_factory=vt.event_loop)
    """,
    # Without the import.
    """
        import asyncio

        def runs(vt):
            asyncio.run(main(), loop_factory=vt.event_loop)
    """,
])
def test_other_loops_are_left_alone(source):
    assert _calls(source) == ["run", "main"]


def test_event_loop_needs_a_compiled_program():
    with pytest.raises(NotImplementedError):
        vt.event_loop()


@pytest.mark.integration
def test_loops_in_virtual_threads(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "program.py"
    main.write_text((HERE / "asyncio_vthread_loop_program.py").read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / "program.bin"
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert (run.returncode, run.stdout) == (0, EXPECTED)
    # As in CPython, a closed Runner leaves the coroutine that it is given: once in an ordinary thread, once in a virtual one.
    warned = [line for line in run.stderr.splitlines() if not line.startswith("  ")]
    assert len(warned) == 2 and all(
        line.endswith("RuntimeWarning: coroutine 'increment' was never awaited") for line in warned), run.stderr
