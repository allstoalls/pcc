"""Values that cross a park inside an expression.

``name := value`` with a value that parks read ``name`` in front of the park,
as if it were an operand, and raised NameError. A generator did not keep a
name that only ``:=`` binds in its frame, so the first resumption lost it. The
result of a parking call to an ``-> int`` function went through a machine
integer: a result outside 64 bits raised OverflowError.

CPython prints the same expected output for the programs without their parks.
"""

import subprocess
import textwrap


ASSIGNMENT_EXPRESSIONS = """
    import pcc.virtual_thread as vt

    def wait(value):
        vt.yield_now()
        return value

    def count(value: int) -> int:
        vt.yield_now()
        return value

    def text(value: str) -> str:
        vt.yield_now()
        return value

    class Box:
        def __init__(self, n: int):
            self.n = n
        def get(self) -> int:
            vt.yield_now()
            return self.n

    def typed():
        x = (a := count(3)) + (b := count(4))
        print("typed", x, a, b, (c := text("s")) + c, c)
        print("order", (x, (x := count(9)), x))
        total = 0
        while (a := count(a - 1)) > 0:
            total += a
        print("while", total, a)
        if (n := count(5)) > 4 and (m := count(n)) < 9:
            print("if", n, m)
        else:
            m = -1
        print("m", m)
        print("cond", (y := count(1)) if (z := count(0)) else (y := count(2)), y, z)
        box = Box(7)
        print("method", (v := box.get()) + v, [v, (w := box.get())], w)
        d = {(k := text("k")): (e := count(2))}
        print("dict", d, k, e)
        print("many", [(q := count(i)) for i in range(3)], q, {(r := wait(i)) for i in (4,)}, r)
        print("big", (g := count(1 << 80)), g)
        print("nested", (o := (p := wait([1]))) is p, o)
        f = lambda t: (inner := t) + inner
        print("lambda", f(count(2)))

    main = vt.spawn(typed)
    vt.run(1, 100_000)
    print(repr(vt.exception(main)) if vt.outcome(main) == vt.OUTCOME_RAISED else "done")
"""

ASSIGNMENT_EXPRESSIONS_OUTPUT = """\
typed 7 3 4 ss s
order (7, 9, 9)
while 3 0
if 5 5
m 5
cond 2 2 0
method 14 [7, 7] 7
dict {'k': 2} k 2
many [0, 1, 2] 2 {4} 4
big 1208925819614629174706176 1208925819614629174706176
nested True [1]
lambda 4
done
"""


GENERATORS = """
    def one(items):
        if (n := len(items)) > 1:
            yield "long"
        yield n
        print("after", n)

    def two(items):
        it = iter(items)
        while (item := next(it, None)) is not None:
            yield item
        yield ("end", item)

    def three():
        total = [(last := m) for m in (5, 6)]
        yield total
        yield last

    def four():
        got = (x := (yield 1))
        yield x, got

    for f, a in ((one, ([1, 2],)), (two, ([1, 2],)), (three, ())):
        try:
            print(list(f(*a)))
        except BaseException as e:
            print(f.__name__, type(e).__name__, e)
    g = four()
    next(g)
    print(g.send("sent"))
"""

GENERATORS_OUTPUT = """\
after 2
['long', 2]
[1, 2, ('end', None)]
[[5, 6], 6]
('sent', 'sent')
"""


INTEGERS = """
    import pcc.virtual_thread as vt
    def count(value: int) -> int:
        vt.yield_now()
        return value
    class Box:
        def __init__(self, n: int):
            self.n = n
        def get(self) -> int:
            vt.yield_now()
            return self.n
    def total(n: int) -> int:
        t = 0
        for i in range(count(n)):
            t += count(i)
        return t + count(t) * 2
    def uses() -> int:
        b = Box(1 << 70)
        print(b.get(), b.get() + 1, -count(5), ~count(5), count(3) < count(4), count(1 << 65) > 3)
        x: int = count(1 << 90)
        x += count(1)
        print(x, [10, 20, 30][count(1)], "ab" * count(2), "abcdef"[count(1):count(3)])
        if count(0):
            print("wrong")
        if not count(0) and count(2):
            print("right")
        print(count(7) if count(1) else 0, float(count(3)), f"{count(255):x}", divmod(count(7), count(2)))
        print({count(1): count(2)}, (count(1), count(1 << 64)), max(count(4), count(9)), abs(-count(3)))
        y = count(6) / count(4)
        z = 1.5 * count(2)
        print(y, z, count(2) ** count(70), count(1) << count(66), count(9) // count(2), count(9) % count(4))
        print(vt.call(count, 1 << 77))
        while count(x) > (1 << 90) - 2:
            x -= count(1)
        print(x, total(20))
        return count(1 << 100)

    main = vt.spawn(uses)
    vt.run(1, 100_000)
    print(repr(vt.exception(main)) if vt.outcome(main) == vt.OUTCOME_RAISED else vt.result(main))
"""

INTEGERS_OUTPUT = """\
1180591620717411303424 1180591620717411303425 -5 -6 True True
1237940039285380274899124225 20 abab bc
right
7 3.0 ff (3, 1)
{1: 2} (1, 18446744073709551616) 9 3
1.5 3.0 1180591620717411303424 73786976294838206464 4 1
151115727451828646838272
1237940039285380274899124222 570
1267650600228229401496703205376
"""


def _run(tmp_path, compile_program, archive, program):
    source = tmp_path / "program.py"
    source.write_text(textwrap.dedent(program), encoding="utf-8")
    binary = tmp_path / "program"
    compile_program(str(source), str(binary), backend="self", runtime_archive=str(archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, (result.stdout, result.stderr)
    return result.stdout


def test_assignment_expressions_that_park(tmp_path, python_program_compiler, pcc_runtime_archive):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, ASSIGNMENT_EXPRESSIONS)
    assert output == ASSIGNMENT_EXPRESSIONS_OUTPUT


def test_generators_keep_names_bound_by_assignment_expressions(
    tmp_path, python_program_compiler, pcc_runtime_archive,
):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, GENERATORS)
    assert output == GENERATORS_OUTPUT


def test_integer_results_of_parking_calls_have_no_size_limit(
    tmp_path, python_program_compiler, pcc_runtime_archive,
):
    output = _run(tmp_path, python_program_compiler, pcc_runtime_archive, INTEGERS)
    assert output == INTEGERS_OUTPUT
