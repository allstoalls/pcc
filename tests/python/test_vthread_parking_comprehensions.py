"""A comprehension whose element, condition or inner iterable parks.

Each of them runs once for every item, so a park inside suspends the function
in the middle of the loop. Before, the parking call was evaluated once, in
front of the comprehension: ``[vt.join(t) for t in tasks]`` read an unbound
``t``, and a dictionary or a condition that parked did not compile. The
comprehension is now a loop statement whose container, targets and iterators
live in the generator frame.

A ``print`` with several arguments keeps them in the frame too. It did so only
as a statement of its own: ``return print(wait(1), wait(2))`` did not compile.

``any``, ``all`` and ``next`` read a generator expression only up to the value
they need, so the parks behind that value never happen (the second program).

The last program holds calls of a parking function whose caller is not
resumable, a module body or a lambda. As the operand of another call, such a
call did not compile.
"""

import subprocess
import textwrap


COMPREHENSIONS = """
    import gc
    import pcc.virtual_thread as vt

    events: list = []

    class Token:
        def __init__(self, value):
            self.value = value

        def __del__(self):
            events.append(self.value)

    class Box:
        current = None

    def wait(value):
        vt.yield_now()
        return value

    def odd(value):
        vt.yield_now()
        return value % 2 == 1

    def fail(value):
        vt.yield_now()
        if value == 2:
            raise ValueError(value)
        return Token(value)

    def show(value):
        events.append(value)
        return value

    def containers():
        numbers = [3, 1, 2, 3]
        print([wait(n) for n in numbers], sorted({wait(n) for n in numbers}))
        print({n: wait(n * n) for n in numbers}, {wait(n): -n for n in numbers})
        print(sum(wait(n) for n in numbers), max(wait(n) for n in range(5)))
        print(wait(1) + sum([wait(n) + n for n in numbers]) * wait(2))

    def clauses():
        rows = [[1, 2], [3], []]
        print([wait(n) for row in rows for n in row])
        print([n for row in rows for n in wait(row)])
        print([n for n in range(10) if odd(n) if wait(n) > 3])
        print([[wait(n) * len(row) for n in row] for row in rows])
        print([wait(a + b + c) for a, (b, c) in [(1, (2, 3)), (4, (5, 6))]])
        print([wait(first) + sum(rest) for first, *rest in [(1, 2, 3), (4,)]])
        print([wait(i + n) for i, n in enumerate([10, 20])], [wait(k + v) for k, v in {"a": "b"}.items()])
        print([wait(Box.current) for Box.current in "xy"], Box.current)

    def names(n):
        # The targets hide the function's names only inside the comprehension.
        n = n + 1
        found = [wait(n) for n in [n, n * 2]]
        print(found, n)
        print([wait(n) for n in [wait(n) for n in range(n)]], n)
        calls = [lambda: n for n in [wait(m) for m in (7, 8)] if wait(True)]
        print([call() for call in calls], n)
        print([(last := wait(m)) for m in (5, 6)], last)

    def order():
        events.clear()
        print({show(wait(n)): show(wait(-n)) for n in (1, 2) if show(wait(n * 10))}, events)

    def failure():
        events.clear()
        try:
            print([fail(n) for n in range(4)])
        except ValueError as error:
            print("ValueError", error)
        gc.collect()
        print(sorted(events))
        try:
            return [wait(n) for n in range(3)]
        finally:
            print([wait(n) for n in "cleanup" if wait(n) < "e"])

    def printed(first, second):
        return print(wait(first), wait(second))

    def prints(flag):
        events.clear()
        nothing = print(wait(1), printed(2, 3), sep="-")
        flag and print("yes", wait(4), end=";\\n")
        if print(wait(5), 6) is nothing:
            try:
                raise ValueError("7")
            except ValueError as error:
                return [print(n, wait(error), wait(n + n)) for n in range(2)]

    def everything():
        containers()
        clauses()
        names(1)
        order()
        print(failure())
        print(prints(True), prints(False))

    def ticks(count):
        done = 0
        for _turn in range(count):
            vt.yield_now()
            done += 1
        return done

    main = vt.spawn(everything)
    other = vt.spawn(ticks, 50)
    while vt.outcome(main) == vt.OUTCOME_PENDING:
        vt.run(CARRIERS, 1_000)
    vt.result(main)
"""

COMPREHENSIONS_OUTPUT = """\
[3, 1, 2, 3] [1, 2, 3]
{3: 9, 1: 1, 2: 4} {3: -3, 1: -1, 2: -2}
9 4
37
[1, 2, 3]
[1, 2, 3]
[5, 7, 9]
[[2, 4], [3], []]
[6, 15]
[6, 4]
[10, 21] ['ab']
['x', 'y'] y
[2, 4] 2
[0, 1] 2
[8, 8] 2
[5, 6] 6
{1: -1, 2: -2} [10, 1, -1, 20, 2, -2]
ValueError 2
[0, 1]
['c', 'a']
[0, 1, 2]
2 3
1-None
yes 4;
5 6
0 7 0
1 7 2
2 3
1-None
5 6
0 7 0
1 7 2
[None, None] [None, None]
"""


STOPS = """
    import pcc.virtual_thread as vt

    seen = []

    def wait(value):
        seen.append(value)
        vt.yield_now()
        return value

    def took():
        out = list(seen)
        seen.clear()
        return out

    def run():
        vs = [1, 2, 3]
        print(any(wait(v) == 2 for v in vs), took())
        print(all(wait(v) < 2 for v in vs), took())
        print(any(wait(v) > 9 for v in vs), all(wait(v) for v in vs), took())
        print(next(wait(v) for v in vs), took())
        print(next((wait(v) for v in vs if wait(v) > 1), None), took())
        print(next((wait(v) for v in vs if v > 9), -1), took())
        print(any(wait(a) + wait(b) == 3 for a in vs for b in vs if b), took())
        print(next((a, wait(b)) for a in vs if wait(a) > 1 for b in vs if b > 2), took())
        if any((hit := wait(v)) == 2 for v in vs):
            print("hit", hit, took())
        try:
            next(wait(v) for v in vs if v > 9)
        except StopIteration as e:
            print("stop", e.args)
        d = 7
        print(next((wait(v) for v in vs if v > 9), d), next((wait(v) for v in vs), d), took())
        print(next((wait(v) for v in wait([])), wait(4)), next((wait(v) for v in wait([5])), wait(6)), took())

    main = vt.spawn(run)
    vt.run(1, 100_000)
    vt.result(main)
"""

STOPS_OUTPUT = """\
True [1, 2]
False [1, 2]
False True [1, 2, 3, 1, 2, 3]
1 [1]
2 [1, 2, 2]
-1 []
True [1, 1, 1, 2]
(2, 3) [1, 2, 3]
hit 2 [1, 2]
stop ()
7 1 [1]
4 5 [[], 4, [5], 6, 5]
"""


SYNCHRONOUS = """
    import pcc.virtual_thread as vt

    def turn():
        vt.yield_now()

    def add(left: int, right: int) -> int:
        with vt.scope() as s:
            s.spawn(turn)
        return left + right

    def pair(left, right):
        with vt.scope() as s:
            s.spawn(turn)
        return [left, right]

    def apply(function, *args):
        return function(*args)

    print(str(add(1, 2)), len(pair(1, 2)), [pair(3, 4), add(5, 6)], max(add(1, 1), add(1, 0)))
    print(sorted([3, 1, 2], key=lambda n: add(-n, 0)), apply(lambda n: pair(n, n), 7))
    print({"key": pair(1, 2)}, "%s" % pair(8, 9), pair(1, 2)[1], pair("a", "b") + pair("c", "d"))
    named = lambda n: str(add(n, n))
    print(named(4), [pair(n, add(n, 1)) for n in range(2)])
"""

SYNCHRONOUS_OUTPUT = """\
3 2 [[3, 4], 11] 2
[3, 2, 1] [7, 7]
{'key': [1, 2]} [8, 9] 2 ['a', 'b', 'c', 'd']
8 [[0, 1], [1, 2]]
"""


def _run(tmp_path, compile_program, archive, program):
    source = tmp_path / "program.py"
    source.write_text(textwrap.dedent(program), encoding="utf-8")
    binary = tmp_path / "program"
    compile_program(str(source), str(binary), backend="self", runtime_archive=str(archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, (result.stdout, result.stderr)
    return result.stdout


def test_comprehensions_that_park(tmp_path, python_program_compiler, pcc_runtime_archive):
    program = COMPREHENSIONS.replace("CARRIERS", "2")
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, program)
    assert output == COMPREHENSIONS_OUTPUT


def test_any_all_and_next_stop_at_the_value_they_need(tmp_path, python_program_compiler, pcc_runtime_archive):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, STOPS)
    assert output == STOPS_OUTPUT


def test_parking_calls_as_operands_of_a_synchronous_caller(
    tmp_path, python_program_compiler, pcc_runtime_archive,
):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, SYNCHRONOUS)
    assert output == SYNCHRONOUS_OUTPUT
