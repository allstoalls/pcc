"""``with vt.scope() as s:`` runs tasks that end before the block does."""

import subprocess
import textwrap

import pytest

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.pipeline_import_scan import _source_uses_vthread_scope
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.types import PyFrontendError


README = """
    import pcc.virtual_thread as vt

    def worker(number: int) -> int:
        vt.sleep_current(100)          # milliseconds; parks only this virtual thread
        return number

    with vt.scope() as s:
        tasks = [s.spawn(worker, number) for number in range(10_000)]

    print(sum(task.result() for task in tasks))    # 49995000
"""


# Every statement form, in a virtual thread and in the main thread.
PLACES = """
    import pcc.virtual_thread as vt
    from pcc.virtual_thread import scope as open_scope

    def add(left: int, right: int) -> int:
        vt.sleep_current(3)
        return left + right

    def plain(text: str) -> str:
        return text + "!"

    def family(base: int) -> int:
        with vt.scope() as s:
            tasks = [s.spawn(add, base, number) for number in range(4)]
            total = tasks[0].result()       # waits in the block
        for task in tasks:
            total += task.result()
        return total

    def returns_from_block(base: int) -> int:
        with open_scope() as s:
            s.spawn(add, base, 1)
            task = s.spawn(add, base, base)
            return task.result()

    def leaves_loop() -> int:
        turns = 0
        while True:
            with vt.scope() as s:
                turns += s.spawn(add, 1, 0).result()
                if turns == 3:
                    break
                continue
        return turns

    class Server:
        def __init__(self) -> None:
            self.count = 0

        def handle(self, number: int) -> int:
            vt.sleep_current(1)
            return number

        def serve(self, number: int) -> int:
            with vt.scope(timeout=30) as s:
                tasks = [s.spawn(self.handle, item) for item in range(number)]
            self.count = sum(task.result() for task in tasks)
            return self.count

    def everything() -> list:
        with vt.scope() as outer, vt.scope() as inner:
            a = outer.spawn(family, 10)
            b = inner.spawn(returns_from_block, 21)
            c = outer.spawn(leaves_loop)
            d = inner.spawn(Server().serve, 5)
            e = outer.spawn(plain, "plain")
            f = inner.spawn(lambda: add(1, 1))
            g = outer.spawn(lambda extra, base=5: add(base, extra), 6)
            waits = [task.result() for task in (a, b, c)]
            waits.extend(task.result() for task in (d, e))
        return waits + [f.result(), g.result()]

    with vt.scope():
        pass
    print(everything())
    with vt.scope() as s:
        inside = s.spawn(everything)
        s.spawn(lambda: print(add(2, 3), str(add(3, 3))))
        inside.result()
    print(inside.result())
"""


ERRORS = """
    import pcc.virtual_thread as vt
    from threading import Lock

    lock = Lock()
    log: list = []
    waiting: list = []

    def note(text: str) -> None:
        with lock:
            log.append(text)

    def fail(error, others: int) -> None:
        while len(waiting) < others:
            vt.sleep_current(1)
        raise error

    def slow(name: str) -> str:
        try:
            waiting.append(name)
            vt.sleep_current(60_000)
        finally:
            vt.sleep_current(5)
            note(name + " cleaned up")
        return name

    def bad_cleanup() -> None:
        try:
            waiting.append("bad")
            vt.sleep_current(60_000)
        finally:
            raise KeyError("cleanup")

    def show(title: str, error) -> None:
        print(title, type(error).__name__, error, sorted(log), getattr(error, "__notes__", []))
        log.clear()
        waiting.clear()

    def first_task_error() -> None:
        first = ValueError("first")
        try:
            with vt.scope() as s:
                cancelled = [s.spawn(slow, "a"), s.spawn(slow, "b")]
                s.spawn(bad_cleanup)
                failing = s.spawn(fail, first, 3)
        except ValueError as error:
            show("task", error)
            print(error is first, isinstance(error, ValueError))
        for task in cancelled + [failing]:
            try:
                print(task.result())
            except (RuntimeError, ValueError) as error:
                print(type(error).__name__, error)

    def block_error() -> None:
        try:
            with vt.scope() as s:
                s.spawn(slow, "c")
                while not waiting:
                    s.spawn(pause).result()
                raise LookupError("block")
        except LookupError as error:
            show("block", error)

    def pause() -> None:
        vt.sleep_current(1)

    def failed_result_in_block() -> None:
        # The cancelled sibling's result() is a consequence, not the error.
        try:
            with vt.scope() as s:
                sibling = s.spawn(slow, "d")
                s.spawn(fail, OSError("disk"), 1)
                sibling.result()
        except OSError as error:
            show("result", error)

    def endless_spawns() -> None:
        try:
            with vt.scope() as s:
                s.spawn(fail, OSError("listener"), 0)
                while True:
                    s.spawn(pause).result()
        except OSError as error:
            show("spawn", error)

    def after_the_block() -> None:
        with vt.scope() as s:
            pass
        try:
            s.spawn(pause)
        except RuntimeError as error:
            print(type(error).__name__, error)

    def everything() -> None:
        first_task_error()
        block_error()
        failed_result_in_block()
        endless_spawns()
        after_the_block()

    everything()
    print("-- in a virtual thread")
    with vt.scope() as s:
        s.spawn(everything)
"""

ERRORS_OUTPUT = """\
task ValueError first ['a cleaned up', 'b cleaned up'] ["also failed: KeyError: 'cleanup'"]
True True
TaskCancelled virtual thread cancelled
TaskCancelled virtual thread cancelled
ValueError first
block LookupError block ['c cleaned up'] []
result OSError disk ['d cleaned up'] []
spawn OSError listener [] []
RuntimeError cannot spawn in a scope whose block has ended
"""


TIMEOUT = """
    import pcc.virtual_thread as vt
    from time import monotonic

    log: list = []

    def quick(number: int) -> int:
        vt.sleep_current(1)
        return number

    def slow() -> None:
        try:
            vt.sleep_current(60_000)
        finally:
            vt.sleep_current(5)
            log.append("cleaned up")

    def parent() -> None:
        # Cancelling a task that has its own scope ends the inner tasks first.
        try:
            with vt.scope() as s:
                s.spawn(slow)
                s.spawn(slow)
        finally:
            log.append("parent")

    def late() -> None:
        started = monotonic()
        try:
            # Long enough for quick() on a machine with much else to do.
            with vt.scope(timeout=0.75) as s:
                done = s.spawn(quick, 7)
                s.spawn(parent)
        except TimeoutError as error:
            print(type(error).__name__, error, log, done.result())
        print(0.75 <= monotonic() - started < 20)
        log.clear()

    def in_time() -> None:
        # The limit is for tasks: a block that outlives it is not an error.
        with vt.scope(timeout=0.75) as s:
            task = s.spawn(quick, 8)
            task.result()
            wait(800)
        print(task.result())
        for limit in (None, 60, 1e300):
            with vt.scope(timeout=limit) as s:
                task = s.spawn(quick, 9)
            print(task.result())

    def wait(milliseconds: int) -> None:
        until = monotonic() + milliseconds / 1000
        while monotonic() < until:
            if vt.current() is not None:
                vt.sleep_current(1)

    def no_time() -> None:
        for limit in (0, -1.5):
            try:
                with vt.scope(timeout=limit) as s:
                    s.spawn(quick, 1)
            except TimeoutError as error:
                print(error)

    def wrong() -> None:
        for limit in ("5", float("nan")):
            try:
                with vt.scope(timeout=limit) as s:
                    print("unreachable")
            except (TypeError, ValueError) as error:
                print(type(error).__name__, error)

    def everything() -> None:
        late()
        in_time()
        no_time()
        wrong()

    everything()
    print("-- in a virtual thread")
    with vt.scope() as s:
        s.spawn(everything)
"""

TIMEOUT_OUTPUT = """\
TimeoutError tasks were still running after 0.75 seconds ['cleaned up', 'cleaned up', 'parent'] 7
True
8
9
9
9
tasks were still running after 0 seconds
tasks were still running after -1.5 seconds
TypeError timeout must be a number of seconds or None, not str
ValueError timeout must not be NaN
"""


# The scope shares the scheduler with vt.spawn and vt.run.
MIXED = """
    import pcc.virtual_thread as vt
    import threading

    def worker(number: int) -> int:
        vt.sleep_current(2)
        return number

    def joins(thread) -> int:
        return vt.join(thread)

    def scoped(number: int) -> int:
        with vt.scope() as s:
            tasks = [s.spawn(worker, item) for item in range(number)]
        return sum(task.result() for task in tasks)

    old = vt.spawn(worker, 5)
    with vt.scope() as s:
        task = s.spawn(joins, old)
    print(task.result(), vt.result(old))

    old = vt.spawn(scoped, 10)
    while vt.outcome(old) == vt.OUTCOME_PENDING:
        vt.run(4, 1_000)
    print(vt.result(old))

    print(vt.carrier_pool_start(2))
    with vt.scope() as s:
        task = s.spawn(scoped, 20)
    print(task.result(), vt.carrier_pool_stop())

    # Several ordinary threads, each with its own scopes.
    totals: list = []
    lock = threading.Lock()

    def ordinary(number: int) -> None:
        for _turn in range(20):
            with vt.scope() as s:
                task = s.spawn(scoped, number)
            with lock:
                totals.append(task.result())

    threads = [threading.Thread(target=ordinary, args=(number,)) for number in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    print(len(totals), sum(totals))
"""


# Dropping a task's arguments may run a finalizer that uses the scope again.
FINALIZER = """
    import pcc.virtual_thread as vt

    tasks: list = []

    class Resource:
        def __init__(self, scope):
            self.scope = scope

        def __del__(self):
            tasks.append(self.scope.spawn(double, 21))

    def double(number: int) -> int:
        return number * 2

    def use(resource) -> str:
        return type(resource).__name__

    with vt.scope(timeout=20) as s:
        tasks.append(s.spawn(use, Resource(s)))
    print([task.result() for task in tasks])
"""


def _run(tmp_path, compile_program, archive, program):
    source = tmp_path / "program.py"
    source.write_text(textwrap.dedent(program), encoding="utf-8")
    binary = tmp_path / "program"
    compile_program(str(source), str(binary), backend="self", runtime_archive=str(archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, (result.stdout, result.stderr)
    return result.stdout


def test_readme_program(tmp_path, python_program_compiler, pcc_runtime_archive):
    assert _run(tmp_path, python_program_compiler, pcc_runtime_archive, README) == "49995000\n"


def test_block_end_waits_wherever_the_statement_is(
    tmp_path, python_program_compiler, pcc_runtime_archive,
):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, PLACES)
    line = "[56, 42, 3, 10, 'plain!', 2, 11]\n"
    assert output == line + "5 6\n" + line


def test_first_error_ends_the_block_after_cleanup(
    tmp_path, python_program_compiler, pcc_runtime_archive,
):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, ERRORS)
    assert output == ERRORS_OUTPUT + "-- in a virtual thread\n" + ERRORS_OUTPUT


def test_timeout_cancels_tasks_and_waits_for_cleanup(
    tmp_path, python_program_compiler, pcc_runtime_archive,
):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, TIMEOUT)
    assert output == TIMEOUT_OUTPUT + "-- in a virtual thread\n" + TIMEOUT_OUTPUT


def test_scope_and_spawned_threads_share_the_scheduler(
    tmp_path, python_program_compiler, pcc_runtime_archive,
):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, MIXED)
    assert output == "5 5\n45\n2\n190 2\n80 80\n"


def test_a_finalizer_of_an_argument_can_spawn_in_the_scope(
    tmp_path, python_program_compiler, pcc_runtime_archive,
):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, FINALIZER)
    assert output == "['Resource', 42]\n"


def _scope_calls(source):
    module = parse_and_lift(textwrap.dedent(source), "program.py", "program")
    hidden = [stmt for stmt in module.body
              if isinstance(stmt, pa.ImportFrom) and stmt.module == "_pcc_vthread_scope"]
    return module, hidden


def test_only_a_name_bound_by_its_import_is_rewritten():
    module, hidden = _scope_calls("""
        '''Docstring.'''
        from __future__ import annotations
        import pcc.virtual_thread as vt

        def proven():
            with vt.scope() as s:
                pass

        def shadowed(vt):
            with vt.scope() as s:
                pass
    """)
    assert len(hidden) == 1 and module.body.index(hidden[0]) == 2
    proven, shadowed = [stmt for stmt in module.body if isinstance(stmt, pa.FuncDef)]
    assert isinstance(proven.body[-1], pa.Try)
    assert isinstance(shadowed.body[-1], pa.With)


def test_results_and_spawned_lambdas_are_rewritten_where_a_scope_is():
    module, hidden = _scope_calls("""
        import pcc.virtual_thread as vt
        import exam

        def outside(task):
            return task.result()

        def inside(task, other):
            with vt.scope() as s:
                one = s.spawn(lambda n: n, 1)
                two = [s.spawn(lambda: n) for n in range(2)]
            return one.result(), exam.result(), task.result(timeout=1), two[0].result
    """)
    assert [name for name, _alias in hidden[0].names] == ["Scope", "finish", "result"]
    outside, inside = [stmt for stmt in module.body if isinstance(stmt, pa.FuncDef)]
    assert outside.body[0].value.func.name == "result"
    values = inside.body[-1].value.elems
    assert values[0].func.ident == hidden[0].names[2][1] and values[0].args[0].ident == "one"
    assert values[1].func.name == "result" and values[2].func.name == "result"
    assert isinstance(values[3], pa.Attr)
    # The lambda of an ordinary statement becomes a function before it. One in
    # a comprehension can read the comprehension's names and stays.
    block = [stmt for stmt in inside.body if isinstance(stmt, pa.Try)][0].body
    function, one, two = block[-3:]
    assert isinstance(function, pa.FuncDef) and [arg.name for arg in function.args] == ["n"]
    assert one.value.args[0].ident == function.name
    assert "Lambda" in repr(two)


def test_a_module_without_scopes_is_unchanged():
    _module, hidden = _scope_calls("""
        import pcc.virtual_thread as vt

        def scope():
            return vt.current()

        with open("scope") as s:
            pass
    """)
    assert hidden == []


@pytest.mark.parametrize("statement, message", [
    ("with vt.scope(5) as s:\n    pass\n", "takes only the keyword argument timeout"),
    ("with vt.scope(limit=5) as s:\n    pass\n", "takes only the keyword argument timeout"),
    ("async def f():\n    async with vt.scope() as s:\n        pass\n", "not an async context manager"),
    ("async def f():\n    with vt.scope() as s:\n        pass\n", "cannot be used in an async function"),
    ("def f():\n    with vt.scope() as s:\n        yield s\n", "cannot be used in a generator"),
])
def test_wrong_statements_are_rejected_at_their_line(statement, message):
    with pytest.raises(PyFrontendError, match=message) as caught:
        parse_and_lift("import pcc.virtual_thread as vt\n" + statement, "program.py", "program")
    assert "program.py:" in str(caught.value)


@pytest.mark.parametrize("statement", [
    "s = vt.scope()\n",
    "limits = vt.scope() if vt else None\n",
    "def f():\n    global vt\n    vt = None\nwith vt.scope() as s:\n    pass\n",
])
def test_scope_outside_a_with_statement_does_not_compile(tmp_path, statement):
    from pcc.frontends.python.codegen.errors import L1CodegenError
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.type_infer import infer_module

    module = parse_and_lift("import pcc.virtual_thread as vt\n" + statement, "program.py", "program")
    typed = infer_module(module)
    with pytest.raises(L1CodegenError, match="must be the context expression of a with statement"):
        L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on").generate(typed)


def test_import_scan_adds_the_scope_module_only_where_it_is_used():
    assert _source_uses_vthread_scope("import pcc.virtual_thread as vt\nwith vt.scope() as s: pass\n")
    assert _source_uses_vthread_scope("from pcc import virtual_thread\nvirtual_thread.scope()\n")
    assert _source_uses_vthread_scope("from pcc.virtual_thread import (\n    scope,\n)\n")
    assert not _source_uses_vthread_scope("import pcc.virtual_thread as vt\nscope = vt.run(1)\n")
    assert not _source_uses_vthread_scope("virtual_thread = 'pcc.virtual_thread'\nscope()\n")
