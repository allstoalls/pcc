"""A class named by a hint does not decide what its fields and properties are."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

import pcc
from tests.python.guarded_call_ir import hot_dynamic_calls


_BOX = '''
class Item:
    def __init__(self, v: int) -> None:
        self.v: int = v
        self.log: list = []


class Box:
    def __init__(self, n: int) -> None:
        self.n: int = n
        self.name = "box" + str(n)
        self.item: Item = Item(n)

    def own(self) -> int:
        self.n = self.n + 1
        return self.n


class Holder:
    def __init__(self, box: Box) -> None:
        self.first = "holder"
        self.box: Box = box
'''

_ACCESS = '''
def read_int(b: Box):
    return b.n


def read_object(b: Box):
    return b.name


def read_alias(value):
    b: Box = value
    return b.n


def read_operands(b: Box, c: Box):
    return [b.n, c.n, b.name + c.name, str(b.n)]


def read_chain(b: Box):
    return b.item.v


def read_holder(h: Holder):
    return h.box.n, h.box.name


def read_elements(boxes: list[Box]):
    return [b.name for b in boxes], boxes[0].n


def write_int(b: Box):
    b.n = 9
    return b.n


def write_object(b: Box, value):
    b.name = value
    return b.name


def write_chain(b: Box):
    b.item.v = 12
    return b.item.v


def augment(b: Box):
    b.n += 2
    return b.n
'''

_RECEIVERS = '''
class Fake:
    """The same names in other positions."""

    def __init__(self) -> None:
        self.other = "other"
        self.item = Item(70)
        self.name = "fake"
        self.n = 50


class Few:
    def __init__(self) -> None:
        self.only = "only"


class Sub(Box):
    def __init__(self, n: int) -> None:
        super().__init__(n)
        self.tail = "tail"


class Computed(Box):
    """A property hides the field that Box stores."""

    def __init__(self) -> None:
        self.saved = {}
        super().__init__(3)

    @property
    def n(self):
        return self.saved["n"] + 100

    @n.setter
    def n(self, value):
        self.saved["n"] = value


class Hooked(Box):
    def __getattribute__(self, name):
        if name == "n":
            return 31
        return super().__getattribute__(name)


class Missing:
    def __getattr__(self, name):
        if name == "item":
            return Item(8)
        if name.startswith("__"):
            raise AttributeError(name)
        return 41


class ClassLevel:
    n = 77
    name = "class"
    item = Item(5)


class Slotted:
    __slots__ = ("name", "n", "item")

    def __init__(self) -> None:
        self.name = "slotted"
        self.n = 8
        self.item = Item(6)


class Late:
    pass


def late():
    value = Late()
    value.name = "late"
    value.n = 9
    value.item = Item(4)
    return value


def unset():
    value = Box(4)
    del value.n
    return value


def replaced_dict():
    value = Box(4)
    value.__dict__ = {"n": 61, "name": "dict", "item": Item(62)}
    return value


KINDS = [("Box", lambda: Box(5)), ("Fake", Fake), ("Few", Few), ("Sub", lambda: Sub(6)),
         ("Computed", Computed), ("Hooked", lambda: Hooked(7)), ("Missing", Missing),
         ("ClassLevel", ClassLevel), ("Slotted", Slotted), ("late", late), ("unset", unset),
         ("replaced_dict", replaced_dict), ("None", lambda: None), ("int", lambda: 3),
         ("str", lambda: "s"), ("list", lambda: [1, 2])]


def attributes(value):
    """Every field but the nested Item, whose repr is an address."""
    try:
        fields = vars(value)
    except TypeError:
        return None
    return sorted((key, item) for key, item in fields.items() if key != "item")


def attempt(label, function, value):
    try:
        result = repr(function(value))
    except AttributeError:
        result = "AttributeError"
    except TypeError:
        result = "TypeError"
    print(label, result, attributes(value))
'''


_PROPERTIES = '''
class Triple:
    def __get__(self, obj, owner):
        return ("triple", obj.n)

    def __set__(self, obj, value):
        obj.n = value * 3

    def __delete__(self, obj):
        obj.n = -1


class Box:
    triple = Triple()

    def __init__(self, n: int) -> None:
        self.n = n

    @property
    def ok(self) -> bool:
        return self.n > 1

    @property
    def size(self) -> int:
        return self.n * 2

    @size.setter
    def size(self, value: int) -> None:
        self.n = value

    @size.deleter
    def size(self) -> None:
        self.n = 0

    @property
    def rate(self) -> float:
        return self.n * 0.5

    @property
    def text(self) -> str:
        return "t" + str(self.n)
'''

_ALIASES = '''
class Holder:
    def __init__(self, box: Box) -> None:
        self.box: Box = box


def test_ok(h: Holder):
    b = h.box
    if b.ok:
        return "yes"
    return "no"


def loop_ok(h: Holder):
    b = h.box
    count = 0
    while b.ok and count < 3:
        count += 1
    return count, not b.ok, b.ok


def stepped(h: Holder):
    def steps():
        b = h.box
        for turn in range(3):
            if b.ok:
                rate = b.rate
                yield turn, rate + 1.0
            b.size = turn

    return list(steps())


def captured(h: Holder):
    b = h.box

    def inner():
        return "yes" if b.ok else "no"

    first = inner()
    b = Box(1)
    return first, inner()


def rate_twice(h: Holder):
    b = h.box
    rate = b.rate
    return rate * 2.0


def text_size(h: Holder):
    b = h.box
    return len(b.text), b.text + "!"


def size_next(h: Holder):
    b = h.box
    return b.size + 1, b.size


def set_size(h: Holder):
    b = h.box
    b.size = 21
    return b.size


def add_size(h: Holder):
    b = h.box
    b.size += 4
    return b.size


def delete_size(h: Holder):
    b = h.box
    del b.size
    return b.size


def set_triple(h: Holder):
    b = h.box
    b.triple = 5
    return b.triple


def delete_triple(h: Holder):
    b = h.box
    del b.triple
    return b.triple
'''

_VALUES = '''
class Box:
    def __init__(self, n: int) -> None:
        self.n: int = n
        self.name = "x"
        self.rate: float = 1.5
        self.on: bool = True

    def scaled(self, x) -> float:
        return x * 1.5

    def above(self, x) -> bool:
        return x > 0
'''


def _write(tmp_path, layout, main, classes=_BOX, names="Box, Holder, Item"):
    """One module, or the classes in ``lib`` and their users in ``main``."""
    if layout == "same":
        (tmp_path / "main.py").write_text(classes + main, encoding="utf-8")
        return ["main"]
    (tmp_path / "lib.py").write_text(classes, encoding="utf-8")
    (tmp_path / "main.py").write_text("from lib import " + names + "\n" + main, encoding="utf-8")
    return ["main", "lib"]


def _ir(tmp_path, names):
    from pcc.frontends.python.pipeline import compile_python_multi

    out = tmp_path / "combined.ll"
    compile_python_multi([str(tmp_path / (name + ".py")) for name in names], str(out),
                         emit_llvm_only=True, entry_module="main", module_names=names)
    return out.read_text(encoding="utf-8")


def _functions(tmp_path, names):
    return dict(re.findall(r"^define[^\n]*?@\"?([\w.$]+)\"?\([^\n]*\{\n(.*?)^\}",
                           _ir(tmp_path, names), re.DOTALL | re.MULTILINE))


def _run_native(tmp_path, names, archive, expected, library=()):
    from pcc.frontends.python.pipeline import compile_python_multi

    native = tmp_path / "native"
    sources = [str(tmp_path / (name + ".py")) for name in names]
    sources += [str(Path(pcc.__file__).parent / "stdlib" / (name + ".py")) for name in library]
    compile_python_multi(sources, str(native),
                         entry_module="main", module_names=[*names, *library], backend="self",
                         ir_scaffold_mode="on", runtime_archive=str(archive))
    actual = subprocess.run([str(native)], capture_output=True, timeout=60)
    assert (actual.returncode, actual.stdout.decode(), actual.stderr) == (0, expected, b"")


def _run_both(tmp_path, names, archive, library=()):
    """Compare with CPython; ``library`` names the pcc.stdlib modules used."""
    reference = subprocess.run([sys.executable, str(tmp_path / "main.py")],
                               capture_output=True, timeout=30)
    assert (reference.returncode, reference.stderr) == (0, b"")
    _run_native(tmp_path, names, archive, reference.stdout.decode(), library)


@pytest.mark.parametrize("layout", ("same", "imported"))
def test_unproven_receivers_never_use_a_bare_slot(tmp_path, layout):
    functions = _functions(tmp_path, _write(tmp_path, layout, _ACCESS))
    names = re.findall(r"^def (\w+)", _ACCESS, re.MULTILINE)
    for name in names:
        body = functions["user_main_" + name]
        assert "@py_instance_get_field" not in body, name
        assert "@py_instance_set_field" not in body, name
        assert "@py_obj_get_declared_field(" in body, name
    for name in ("write_int", "write_object"):
        assert functions["user_main_" + name].count("@py_obj_set_declared_field(") == 1


def test_self_keeps_the_slot(tmp_path):
    functions = _functions(tmp_path, _write(tmp_path, "same", ""))
    body = functions["user_main_Box_own"]
    assert "@py_instance_get_field_named(" in body
    assert "@py_instance_assign_field_named(" in body
    assert "_declared_field(" not in body
    # The method loads the names from the table that the class statement gives
    # the runtime, which puts the addresses of a base there.
    assert "@.field_names.Box." in body and "@.pyattr." not in body
    assert any("@.field_names.Box." in text and "@py_class_new(" in text for text in functions.values())


def test_private_name_is_the_lexical_one(tmp_path):
    text = '''
class Safe:
    def __init__(self) -> None:
        self.__code: int = 1

    def same(self, other: "Safe") -> bool:
        return other.__code == self.__code
'''
    body = _functions(tmp_path, _write(tmp_path, "same", text))["user_main_Safe_same"]
    assert re.search(r"@py_obj_get_declared_field\([^\n]*_Safe__code", body)


def test_property_body_is_called_only_after_the_live_getter_matches(tmp_path):
    text = _ir(tmp_path, _write(tmp_path, "same", _ALIASES, _PROPERTIES))

    def body(name):
        return re.search(r"^define [^\n]*@user_main_" + name + r"\(.*?^}", text, re.MULTILINE | re.DOTALL)[0]

    for name, getter in (("test_ok", "ok"), ("rate_twice", "rate"), ("text_size", "text")):
        assert "@user_main_Box_" + getter + "(" in body(name), name
    # The arm for any other receiver is the only one that reads by name.
    assert hot_dynamic_calls(text, "user_main_test_ok", "py_obj_getattr") == []
    unguarded = text.replace("@py_obj_property_has_native_getter(", "@py_obj_other(")
    assert hot_dynamic_calls(unguarded, "user_main_test_ok", "py_obj_getattr")
    for name in ("set_size", "add_size", "delete_size", "set_triple", "delete_triple"):
        assert not re.search(r"@user_main_(?:Box|Triple)_", body(name)), name


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("same", "imported"))
def test_properties_follow_the_live_object(tmp_path, threaded_pcc_runtime_archive, layout):
    main = _ALIASES + '''
class Sub(Box):
    @property
    def ok(self) -> bool:
        return False

    @property
    def size(self) -> int:
        return 1000

    @property
    def rate(self) -> float:
        return 99.0

    @property
    def text(self) -> str:
        return "sub"


class Plain:
    """Fields where Box has properties and a descriptor."""

    def __init__(self) -> None:
        self.first = "first"
        self.ok = ""
        self.size = 7
        self.rate = 2.5
        self.text = "stored"
        self.triple = "plain"
        self.n = "plain n"


class Other:
    triple = 12

    def __init__(self) -> None:
        self.first = "first"
        self.seen = []

    @property
    def ok(self) -> bool:
        return self.first == "first"

    @property
    def size(self) -> int:
        return 55

    @size.setter
    def size(self, value) -> None:
        self.seen.append(value)

    @size.deleter
    def size(self) -> None:
        self.seen.append("deleted")

    @property
    def rate(self) -> float:
        return 5.5

    @property
    def text(self) -> str:
        return "other text"


class Raises:
    triple = 4

    @property
    def ok(self) -> bool:
        raise KeyError("ok")

    @property
    def size(self) -> int:
        raise KeyError("size")

    @property
    def rate(self) -> float:
        raise KeyError("rate")

    @property
    def text(self) -> str:
        raise KeyError("text")


class Shy(Box):
    """A hook answers before the property."""

    def __getattribute__(self, name):
        if name == "ok":
            return ["hooked"]
        return super().__getattribute__(name)


KINDS = [("Box", lambda: Box(3)), ("small", lambda: Box(1)), ("Sub", lambda: Sub(4)), ("Plain", Plain),
         ("Other", Other), ("Raises", Raises), ("Shy", lambda: Shy(6)), ("list", lambda: [1, 2]),
         ("None", lambda: None)]
FUNCTIONS = (test_ok, loop_ok, stepped, captured, rate_twice, text_size, size_next, set_size, add_size, delete_size,
             set_triple, delete_triple)


def run(function, kind, make):
    value = make()
    try:
        result = repr(function(Holder(value)))
    except Exception as error:
        result = type(error).__name__
    print(function.__name__, kind, result, [getattr(value, key, None) for key in ("first", "seen", "n")])


# Three times: the first read records the getter that the others compare.
for function in FUNCTIONS:
    for kind, make in KINDS:
        for _ in range(3):
            run(function, kind, make)
kept = Box.ok
for replacement in (property(lambda self: False), 0, property(lambda self: self.n == 3), kept):
    Box.ok = replacement
    for _ in range(3):
        run(test_ok, "replaced", lambda: Box(3))
'''
    _run_both(tmp_path, _write(tmp_path, layout, main, _PROPERTIES, "Box"),
              threaded_pcc_runtime_archive)


_USES = '''
def returned(b: Box):
    return b.rate


def returned_call(b: Box):
    return b.scaled(1)


def returned_bool(b: Box):
    return b.above(1)


def displayed(b: Box):
    return [b.rate, b.on, b.scaled(1), b.above(1)], (b.on, b.n), {"rate": b.rate, "call": b.scaled(1)}


def in_set(b: Box):
    return sorted(map(str, {b.rate, b.n}))


def appended(b: Box):
    out = []
    out.append(b.rate)
    out.append(b.scaled(1))
    out.append(b.on)
    return out


def passed(b: Box, function):
    return function(b.rate, b.scaled(1), b.on, b.n)


def printed(b: Box):
    print(b.rate, b.scaled(1), b.on, b.n)


def formatted(b: Box):
    return f"{b.rate} {b.scaled(1)} {b.on} {b.n}"


def stored(b: Box, table: dict, items: list, target):
    table["rate"] = b.rate
    items[0] = b.on
    target.rate = b.rate
    target.call = b.scaled(1)
    return table, items, sorted(vars(target).items())


def compared_to_none(b: Box):
    return b.rate is None, b.on is None, b.n is None, b.scaled(1) is None


def chosen(b: Box):
    return b.rate if b.name else b.on, b.on if b.name else b.rate, b.rate or b.on, b.on and b.rate


def tested(b: Box):
    total = 0
    if b.on:
        total += 1
    if b.above(1):
        total += 2
    if b.rate:
        total += 4
    if not b.scaled(1):
        total += 8
    if b.n:
        total += 16
    return total


def collected(b: Box):
    return [b.rate for _ in range(2)], {1: b.on for _ in range(1)}


def described(b: Box):
    return type(b.rate).__name__, type(b.on).__name__, str(b.rate), repr(b.on), len(str(b.n))
'''

_VALUE_RECEIVERS = '''
class Other:
    """The same names hold unrelated types in another order."""

    def __init__(self, tag) -> None:
        self.zero = tag
        self.on = ["on", tag]
        self.rate = "rate-" + tag
        self.name = 7
        self.n = "n-" + tag

    def scaled(self, x):
        return "scaled-" + str(x)

    def above(self, x):
        return [x]


class Empty:
    def __init__(self) -> None:
        self.on = ""
        self.rate = None
        self.name = None
        self.n = 0

    def scaled(self, x):
        return None

    def above(self, x):
        return {}


class Nothing:
    def __init__(self) -> None:
        self.n = None
        self.on = None
        self.rate = None
        self.name = "nothing"

    def scaled(self, x):
        return None

    def above(self, x):
        return None


class Sub(Box):
    """A property hides the field that Box stores."""

    @property
    def rate(self):
        return 9.25

    @rate.setter
    def rate(self, value):
        self.kept = value

    def scaled(self, x) -> float:
        return x * 10.0
'''


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("same", "imported"))
def test_a_scalar_annotation_does_not_change_the_object(tmp_path, threaded_pcc_runtime_archive, layout):
    main = _USES + _VALUE_RECEIVERS + '''
class Bag:
    pass


def attempt(function, kind, *arguments):
    try:
        print(function.__name__, kind, function(*arguments))
    except Exception as error:
        print(function.__name__, kind, type(error).__name__)


for _ in range(3):
    for kind, make in (("Box", lambda: Box(3)), ("Sub", lambda: Sub(4)), ("Other", lambda: Other("a")),
                       ("Empty", Empty), ("Nothing", Nothing), ("None", lambda: None)):
        for function in (returned, returned_call, returned_bool, displayed, in_set, appended, printed,
                         formatted, compared_to_none, chosen, tested, collected, described):
            attempt(function, kind, make())
        attempt(passed, kind, make(), lambda *values: values)
        attempt(stored, kind, make(), {}, [0], Bag())
'''
    _run_both(tmp_path, _write(tmp_path, layout, main, _VALUES, "Box"),
              threaded_pcc_runtime_archive)


def test_a_value_class_property_keeps_its_direct_call(tmp_path):
    # The receiver is a machine payload; there is no object to look it up on.
    (tmp_path / "main.py").write_text('''from pcc import valueclass


@valueclass
class Pt:
    x: int
    y: int

    @property
    def total(self) -> int:
        return self.x + self.y


class Holder:
    def __init__(self, p) -> None:
        self.p: Pt = p

    def total(self):
        p = self.p
        return p.total


print(Holder(Pt(5, 6)).total())
''', encoding="utf-8")
    text = _ir(tmp_path, ["main"])
    body = re.search(r"^define [^\n]*@user_main_Holder_total\(.*?^}", text, re.MULTILINE | re.DOTALL)[0]
    assert "@user_main_Pt_total(" in body and "@py_obj_getattr(" not in body


_LAZY = '''
class A:
    rate2: float = None

    def __init__(self) -> None:
        self.rate: float = None
        self.n: int = None
        self.on: bool = None
        self.name: str = None

    def none(self):
        return self.rate is None, self.n is None, self.on is None, self.name is None, self.rate2 is None

    def not_none(self):
        return self.rate is not None, self.n is not None, self.on is not None

    def lazy_rate(self):
        if self.rate is None:
            self.rate = 1.5
        return self.rate

    def lazy_n(self):
        if self.n is None:
            self.n = 7
        return self.n

    def lazy_on(self):
        if self.on is None:
            self.on = True
        return self.on

    def values(self):
        return self.rate, self.n, self.on, [self.rate, self.n, self.on], str(self.rate), str(self.on)

    def shown(self):
        print(self.rate, self.n, self.on)
        return f"{self.rate} {self.n} {self.on}"

    def truth(self):
        out = []
        if self.rate:
            out.append("rate")
        if not self.n:
            out.append("no n")
        if self.on:
            out.append("on")
        return out

    def passed(self, function):
        return function(self.rate, self.n, self.on)

    def chosen(self, flag):
        return (self.rate if flag else self.on), (self.on or self.rate), (self.rate or 3.0)


def attempt(label, function):
    try:
        print(label, function())
    except Exception as error:
        print(label, type(error).__name__)


for name in ("none", "not_none", "values", "shown", "truth", "lazy_rate", "lazy_n", "lazy_on"):
    a = A()
    attempt(name, getattr(a, name))
    attempt(name + " again", a.none)
    attempt(name + " values", a.values)
attempt("passed", lambda: A().passed(lambda *v: v))
attempt("chosen", lambda: A().chosen(True))
attempt("chosen", lambda: A().chosen(False))
'''


def test_a_declared_number_field_is_compared_with_none(tmp_path):
    text = _ir(tmp_path, _write(tmp_path, "same", _LAZY, ""))
    body = re.search(r"^define [^\n]*@user_main_A_none\(.*?^}", text, re.MULTILINE | re.DOTALL)[0]
    assert len(re.findall(r"call [^\n]*@py_instance_get_field_named\(", body)) == 4


@pytest.mark.integration
def test_self_keeps_none_in_a_declared_number_field(tmp_path, threaded_pcc_runtime_archive):
    _run_both(tmp_path, _write(tmp_path, "same", _LAZY, ""), threaded_pcc_runtime_archive)


@pytest.mark.integration
def test_a_number_lane_refuses_another_type(tmp_path, threaded_pcc_runtime_archive):
    """A field read as a machine number cannot hold another object: the lane
    raises instead of reading it as zero. A method result stays an object
    until its operation, which raises CPython's own error."""
    main = '''
def local_rate(b: Box) -> float:
    rate = b.rate
    return rate * 2.0


def local_call(b: Box) -> float:
    value = b.scaled(2)
    return value + 1.0
''' + _VALUE_RECEIVERS + '''
for make in (lambda: Box(3), lambda: Sub(4), lambda: Other("a"), Empty):
    for function in (local_rate, local_call):
        for _ in range(2):
            try:
                print(function.__name__, function(make()))
            except TypeError as error:
                print(function.__name__, "TypeError", error)
'''
    lines = []
    for rate, call in (("3.0", "4.0"), ("18.5", "21.0"),
                       ("TypeError must be real number, not str",
                        'TypeError can only concatenate str (not "float") to str'),
                       ("TypeError must be real number, not NoneType",
                        "TypeError unsupported operand type(s) for +: 'NoneType' and 'float'")):
        lines += ["local_rate " + rate] * 2 + ["local_call " + call] * 2
    _run_native(tmp_path, _write(tmp_path, "same", main, _VALUES), threaded_pcc_runtime_archive,
                "\n".join(lines) + "\n")


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("same", "imported"))
def test_field_access_follows_the_live_object(tmp_path, threaded_pcc_runtime_archive, layout):
    main = _ACCESS + _RECEIVERS + '''
def write_pair(value):
    return write_object(value, ("t", 1))


def read_pair(value):
    return read_operands(value, value)


def held(value):
    return read_holder(Holder(value))


def listed(value):
    return read_elements([value, value])


# Three times: the first access records the outcome that the others read.
for function in (read_int, read_object, read_alias, read_pair, read_chain, held, listed,
                 write_int, write_pair, write_chain, augment):
    for kind, make in KINDS:
        for _ in range(3):
            attempt(function.__name__ + " " + kind, function, make())
'''
    _run_both(tmp_path, _write(tmp_path, layout, main), threaded_pcc_runtime_archive)


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("same", "imported"))
def test_field_access_follows_class_changes(tmp_path, threaded_pcc_runtime_archive, layout):
    main = _ACCESS + _RECEIVERS + '''
def both(label):
    for make in (lambda: Box(5), lambda: Sub(6), Fake):
        attempt(label, read_object, make())
        attempt(label, lambda value: write_object(value, "new"), make())


for _ in range(3):
    both("stored")
Box.name = property(lambda self: "computed", lambda self, value: self.log(value))
Box.log = lambda self, value: print("set", value)
both("property")
del Box.name
both("stored again")
Box.name = "class value"
both("class value")
del Box.name


def hook(self, name):
    if name == "name":
        return "hooked"
    return object.__getattribute__(self, name)


Box.__getattribute__ = hook
both("hook")
del Box.__getattribute__
both("no hook")

class Same(Box):
    pass


Same.name = property(lambda self: "same")
value = Box(1)
print(read_object(value))
value.__class__ = Same
print(read_object(value), type(value).__name__)
'''
    _run_both(tmp_path, _write(tmp_path, layout, main), threaded_pcc_runtime_archive)


@pytest.mark.integration
def test_replaced_values_are_released_once(tmp_path, threaded_pcc_runtime_archive):
    main = '''
class Noisy:
    def __init__(self, label) -> None:
        self.label = label

    def __del__(self) -> None:
        print("del", self.label)


class Fake:
    def __init__(self) -> None:
        self.pad = None
        self.name = None


def swap(b: Box, label):
    b.name = Noisy(label)
    return b.name.label


for value in (Box(1), Fake()):
    for step in range(3):
        print(swap(value, type(value).__name__ + str(step)))
    value.name = None
    print("cleared")
'''
    _run_both(tmp_path, _write(tmp_path, "same", main), threaded_pcc_runtime_archive)
