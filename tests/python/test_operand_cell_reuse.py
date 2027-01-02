"""The operand cells of a finished expression serve the code after it.

A function had a cell for every operand in its source. A module body of 20,000
lines had 970 KB of them, each with cleanup programs of its own, and most of
the time of compiling it went there.
"""
import pytest

from pcc.backend.self_backend_ir import _PARSED_INSTRUCTION_KIND_IDS
from pcc.frontends.python.codegen import operand_cells
from pcc.frontends.python.codegen.errors import L1CodegenError
from tests.python.program_comparison import assert_same_as_cpython
from tests.python.test_inline_error_edge_slot_reuse import _callees, _operand_kernel


def _places(tmp_path, monkeypatch, body):
    kernel = _operand_kernel(tmp_path, monkeypatch, body)
    return sum(kernel.instruction_kind_id_by_id(index) == _PARSED_INSTRUCTION_KIND_IDS["alloca"]
               for index in range(len(kernel.instruction_kind_ids)))


@pytest.mark.parametrize("statement", (
    "x = f(f(x, 1), f(x, 2), f(x, 3))",
    "x = f(x, k=f(x), l=[x, f(x)])",
    "x = f(*f(x), x, **f(x))",
    "x = {'a': f(x), 'b': [f(x), x]}",
    "x = [f(x), (x, f(x)), {f(x)}]",
    "x = x[f(x)].y(f(x)) + f(x)",
    "x = f'{f(x)} {x.y!r}'",
    "x.y = f(x) if f(x) else f(f(x))",
    "x[f(x)] = f(x) and f(x, x)",
    "x = lambda y=f(x), *, z=f(x, x): y",
    "x = f(x) < f(x) < f(x)",
    "if f(x):\n        x = f(f(x), x)\n    else:\n        x = f(x, [x])",
    "while f(x):\n        x = f(f(x), x)",
    "assert f(x, f(x)), f(x)",
), ids=lambda text: text.split("\n")[0])
def test_statements_share_their_places(tmp_path, monkeypatch, statement):
    once, often = (_places(tmp_path, monkeypatch, ("    " + statement + "\n") * count) for count in (2, 12))
    assert often == once


@pytest.mark.parametrize("element", ("f(f(x), x)", "[f(x), f(x, x)]", "x.y(f(x))"))
@pytest.mark.parametrize("display", ("f(%s)", "[%s]", "{%s}", "(%s,)"))
def test_elements_share_what_only_their_evaluation_needs(tmp_path, monkeypatch, display, element):
    """One more element needs one more place, the one that keeps its value."""
    few, many = (_places(tmp_path, monkeypatch, "    x = " + display % ", ".join([element] * count) + "\n")
                 for count in (4, 8))
    assert many - few <= 4


def test_a_name_in_a_class_body_is_one_runtime_call(tmp_path, monkeypatch):
    kernel = _operand_kernel(tmp_path, monkeypatch, "    class x(metaclass=f):\n        y = x\n        z = y\n")
    callees = _callees(kernel)
    assert callees.count("py_class_namespace_find") >= 1
    assert "py_exc_matches" not in callees


def test_a_cell_is_checked_each_time_it_is_taken_again(tmp_path, monkeypatch):
    taken = []
    take = operand_cells.OperandCells.take

    def count(self):
        cell = take(self)
        taken.extend([cell] if cell is not None else ())
        return cell

    monkeypatch.setattr(operand_cells.OperandCells, "take", count)
    body = "    x = f(f(x), f(x))\n" * 3
    for asked in ("", "1"):
        taken.clear()
        monkeypatch.setenv("PCC_CHECK_OPERAND_CELLS", asked)
        checks = _callees(_operand_kernel(tmp_path, monkeypatch, body)).count("_pcc_operand_cell_check")
        assert checks == (len(taken) if asked else 0) and len(taken) > 3


class _Cell:
    pass


def _cells(count):
    cells = operand_cells.OperandCells(None, None)
    taken = [_Cell() for _index in range(count)]
    for cell in taken:
        cells.add(cell)
    return cells, taken


def test_only_an_ended_cell_is_given_back():
    cells, (first, second, third) = _cells(3)
    cells.note_end(first)
    cells.note_end(third)
    cells.give_back(0)
    # The one in the middle still has an owner, and the first lies below it.
    assert cells.cursor == 2
    assert cells.take() is third and cells.take() is None
    cells.note_end(second)
    cells.note_end(third)
    cells.give_back(1, result=second)
    assert cells.cursor == 2
    cells.give_back(1)
    assert cells.cursor == 1


def test_a_cell_that_outlives_its_statement_is_never_taken_again():
    cells, (first, second, third) = _cells(3)
    cells.note_end(first)
    cells.note_end(third)
    cells.end_statement(0, 0)
    assert cells.place(second) == -1
    assert [cells.take(), cells.take(), cells.take()] == [first, third, None]


def test_a_container_root_is_free_when_its_statement_ends():
    cells, _taken = _cells(0)
    outer, left, kept = _Cell(), _Cell(), _Cell()
    cells.note_root("fresh", outer)
    for slot in (left, kept):
        cells.note_root("fresh", slot)
    cells.note_root_left(outer)
    cells.note_root_left(left)
    # Another way through the same statement can still have it.
    assert cells.take_root("fresh") is None
    cells.end_statement(0, 1)
    assert cells.take_root("counted") is None
    assert [cells.take_root("fresh"), cells.take_root("fresh")] == [left, None]
    cells.end_statement(0, 0)
    assert [cells.take_root("fresh"), cells.take_root("fresh")] == [outer, None]


def test_the_error_exit_empties_later_operands_first():
    order = operand_cells.ErrorExitCells()
    order.order = [(5, 3), (2, 3), (-1, 1)]
    assert order.position_for(7) == (0, 0)
    assert order.position_for(3) == (1, 3)
    assert order.position_for(0) == (2, 6)
    assert order.position_for(-1) == (2, 6)


def test_a_cell_that_is_only_read_has_no_second_owner():
    class Host:
        _slot_call_only_reads = staticmethod(lambda slot: True)

    with pytest.raises(L1CodegenError, match="only read"):
        operand_cells.check_reused_cell(Host, _Cell())


def test_each_constant_has_a_place_of_its_own(tmp_path, monkeypatch):
    once = _places(tmp_path, monkeypatch, "    f(*(1,), *(1,))\n")
    assert _places(tmp_path, monkeypatch, "    f(*(1,), *(2, 3))\n") == once + 1


CONSTANTS = '''
def f(a, b=2, *items, c=3, **extras):
    return a, b, items, c, extras


class K:
    def m(self, *items):
        return items

    def __getitem__(self, key):
        return key

    def __setitem__(self, key, value):
        self.last = key, value


def operations(k, d, less):
    k[(1, 2)] = (3,)
    d[(1,)] = (2, 3)
    print(k.last, d, k[(1,)], d[(1,)], (1,) in d, (2, 3) in d)
    print(less < (2, 3), (1,) < less, (1,) + less + (4, 5), less == (1, 2), (1, 2) == less)
    print(f(*(1,), *(2, 4, 5), c=3, extra=6), f(*(1,), *(1,)), f(*("a", None), *(True, 1), *(1, True), *(1.5, -0.0), *(0.0,)))
    print(k.m(*(1,), *(2, 3), *()), k.m((1,), (2, 3)), {**{(1,): (2,)}, **{(3,): (4, (5,))}})


operations(K(), {}, (1, 2))
'''


PROGRAM = '''
import collections, traceback

log = []


class V:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        log.append("-" + self.name)

    def __add__(self, other):
        return V(self.name + other.name)

    def __getitem__(self, key):
        return V(self.name + str(key))

    def __iter__(self):
        yield V(self.name + "0")
        yield V(self.name + "1")


def f(*args, k=None):
    return V("f%d" % len(args))


def boom(*args):
    raise OSError("boom")


def show(function, *args):
    log.clear()
    try:
        result = function(*args)
        log.append("= " + (result.name if isinstance(result, V) else repr(result)))
        result = None
    except Exception as error:
        lines = [frame.lineno for frame in traceback.extract_tb(error.__traceback__)]
        log.append([type(error).__name__, str(error), lines[1:]])
        error = None
    print(function.__name__, log)


def nested():
    return f(f(V("a"), V("b")), [V("c"), f(V("d"), (V("e"), V("g")))], *V("h"), k=len(V("i").name))


def nested_error():
    # Nothing holds an argument but the calls that wait for the last one.
    return f(f(V("a"), V("b")), [V("c"), f(V("d"), (V("e"), V("g"))[3])], V("h"))


def operators():
    return (V("a") + V("b"))[V("c").name] + V("d")[1]


def operators_error():
    return (V("a") + V("b"))[V("c").name] + (V("d"), V("e"))[2]


def handled(n):
    out = []
    for k in range(n):
        try:
            out.append(f(V("a"), (V("b"), V("g"))[k * 2], V("c")).name)
        except IndexError as error:
            out.append(f(V(str(error)), V("h")).name)
        finally:
            out.append([f(V("x")), f(V("y"), V("z"))][k % 2].name)
    return out


def returned():
    for value in (V("a"), V("b")):
        try:
            return f(value, f(V("c")))
        finally:
            f(V("d"), f(V("e")))


def conditions(flag):
    return f(V("a") if flag else f(V("b")), flag and f(V("c")) or V("d"), *([V("e")] if flag else []))


def raised_while_cleaning():
    class Noisy(V):
        def __del__(self):
            try:
                f(V("in"), boom())
            except OSError:
                log.append("noisy")

    return f(f(Noisy("n")), V("a"), f(Noisy("m"), V("b")))


def recursive(n):
    return f(V("r%d" % n), recursive(n - 1) if n else V("end"), V("s"))


def generated():
    def values(n):
        for k in range(n):
            got = yield f(V("g"), V("h%d" % k))
            log.append(got and got.name)
            f(f(V("i")), [V("j"), f(V("k"), V("l"))])

    made = values(3)
    return [next(made).name, made.send(f(V("m"))).name, made.close()]


for function, *args in ((nested,), (nested_error,), (operators,), (operators_error,), (handled, 4), (returned,),
                        (conditions, True), (conditions, False), (raised_while_cleaning,), (recursive, 3),
                        (generated,)):
    show(function, *args)
    show(function, *args)


class Names(dict):
    def __missing__(self, key):
        if key == "broken":
            raise ValueError(key)
        raise KeyError(key)


class Meta(type):
    @classmethod
    def __prepare__(meta, name, bases, space=dict):
        return space()

    def __new__(meta, name, bases, namespace, **options):
        return super().__new__(meta, name, bases, dict(namespace))

    def __init__(cls, name, bases, namespace, **options):
        super().__init__(name, bases, namespace)


log.clear()
for space in (dict, Names, lambda: collections.ChainMap({"given": 5}), lambda: collections.defaultdict(None)):
    class Made(metaclass=Meta, space=space):
        x = f(V("a"), V("b"))
        y = [x.name, len([x, x])]
        try:
            z = given + y[1]
        except NameError as error:
            z = str(error)
        try:
            w = broken
        except (NameError, ValueError) as error:
            w = repr(error)
        for i in range(2):
            v = {"i": i, "x": f(V("c%d" % i)).name}
        del x

        def method(self, a=y, *, b: int = len(y)):
            return a, b

    print(Made.y, Made.z, Made.w, Made.v, Made().method(), log)
    log.clear()

for k in range(3):
    try:
        text = f(V("m%d" % k), [V("n"), boom() if k == 1 else f(V("o"))]).name
    except OSError:
        text = "error"
    print(text, log)
    log.clear()
'''


@pytest.mark.integration
def test_values_leave_when_they_did(tmp_path, monkeypatch, python_program_compiler, pcc_runtime_archive):
    """With the check that each cell taken again is null."""
    monkeypatch.setenv("PCC_CHECK_OPERAND_CELLS", "1")
    printed = assert_same_as_cpython(tmp_path, {"main.py": PROGRAM}, python_program_compiler, pcc_runtime_archive)
    assert "name 'given' is not defined" in printed and "noisy" in printed


@pytest.mark.integration
def test_constant_operands_keep_their_values(tmp_path, python_program_compiler, pcc_runtime_archive):
    printed = assert_same_as_cpython(tmp_path, {"main.py": CONSTANTS}, python_program_compiler, pcc_runtime_archive)
    assert "(1, 2, (4, 5), 3, {'extra': 6})" in printed
