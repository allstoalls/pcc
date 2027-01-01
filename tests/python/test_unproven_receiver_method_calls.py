"""A class annotation or an inferred local type does not prove a receiver."""
from __future__ import annotations

import re
import subprocess
import sys

import pytest


_BOX = '''
class Box:
    def __init__(self, n: int) -> None:
        self.n: int = n

    def i(self, k: int) -> int:
        return self.n + k

    def b(self, k: int) -> bool:
        return self.n > k

    def f(self, k: int) -> float:
        return self.n + 0.5

    def s(self, k: int) -> str:
        return "box" + str(self.n)

    def v(self, k: int) -> None:
        print("box.v", self.n, k)

    def __len__(self) -> int:
        return self.n

    def __eq__(self, other: object) -> bool:
        return True

    def __lt__(self, other: object) -> bool:
        return self.n < 100


class Holder:
    def __init__(self, box: Box) -> None:
        self.box: Box = box


def make(value) -> Box:
    return value
'''

_FAKE = '''
class Fake:
    def i(self, k):
        return 99

    def b(self, k):
        return True

    def f(self, k):
        return 9.5

    def s(self, k):
        return "fake"

    def v(self, k):
        print("fake.v", k)
        return "from v"

    def __len__(self):
        return 70

    def __eq__(self, other):
        return False

    def __lt__(self, other):
        return False
'''

# How a call site can come to expect a Box: name, parameter, setup, receiver.
_RECEIVERS = (
    ("param", "box: Box", "", "box"),
    ("annotated_alias", "box: Box", "r: Box = box", "r"),
    ("bare_alias", "box: Box", "r = box", "r"),
    ("annotated_local", "box", "r: Box = box", "r"),
    ("field_alias", "h: Holder", "r = h.box", "r"),
    ("field", "h: Holder", "", "h.box"),
    ("returned", "box", "r = make(box)", "r"),
    ("call_result", "box", "", "make(box)"),
    ("element", "boxes: list[Box]", "r = boxes[0]", "r"),
)
_RETURNS = ("i", "b", "f", "s", "v")


def _calls():
    lines = []
    for name, parameter, setup, receiver in _RECEIVERS:
        for method in _RETURNS:
            lines.append(f"def {name}_{method}({parameter}):")
            if setup:
                lines.append("    " + setup)
            lines.append(f"    return {receiver}.{method}(1)")
            lines.append("")
    return "\n".join(lines)


def _write(tmp_path, layout, main):
    """One module, or the class in ``lib`` and its users in ``main``."""
    if layout == "same":
        (tmp_path / "main.py").write_text(_BOX + main, encoding="utf-8")
        return ["main"]
    (tmp_path / "lib.py").write_text(_BOX, encoding="utf-8")
    (tmp_path / "main.py").write_text(
        "from lib import Box, Holder, make\n" + main, encoding="utf-8")
    return ["main", "lib"]


def _emit(tmp_path, names):
    from pcc.frontends.python.pipeline import compile_python_multi

    out = tmp_path / "combined.ll"
    compile_python_multi([str(tmp_path / (name + ".py")) for name in names], str(out),
                         emit_llvm_only=True, entry_module="main", module_names=names)
    return out.read_text(encoding="utf-8")


def _run_both(tmp_path, names, archive):
    from pcc.frontends.python.pipeline import compile_python_multi

    reference = subprocess.run([sys.executable, str(tmp_path / "main.py")],
                               capture_output=True, timeout=30)
    assert (reference.returncode, reference.stderr) == (0, b"")
    native = tmp_path / "native"
    compile_python_multi([str(tmp_path / (name + ".py")) for name in names], str(native),
                         entry_module="main", module_names=names, backend="self",
                         ir_scaffold_mode="on", runtime_archive=str(archive))
    actual = subprocess.run([str(native)], capture_output=True, timeout=30)
    assert (actual.returncode, actual.stdout.decode(), actual.stderr) == (
        0, reference.stdout.decode(), b"")


def _functions(ir_text):
    for match in re.finditer(r"^define[^\n]*?@\"?([\w.$]+)\"?\([^\n]*\{\n(.*?)^\}",
                             ir_text, re.DOTALL | re.MULTILINE):
        yield match.group(1), match.group(2)


def _body_calls(body, target):
    """The block of every direct call of ``target``."""
    block = ""
    found = []
    for line in body.splitlines():
        label = re.match(r'"?([\w.$-]+)"?:', line)
        if label is not None:
            block = label.group(1)
        if re.search(r"call [^\n]*@" + re.escape(target) + r"\(", line):
            found.append(block)
    return found


@pytest.mark.parametrize("layout", ("same", "imported"))
def test_every_unproven_receiver_checks_the_live_method(tmp_path, layout):
    functions = dict(_functions(_emit(tmp_path, _write(tmp_path, layout, _calls()))))
    owner = "main" if layout == "same" else "lib"
    for name, _parameter, _setup, _receiver in _RECEIVERS:
        for method in _RETURNS:
            body = functions[f"user_main_{name}_{method}"]
            blocks = _body_calls(body, f"user_{owner}_Box_{method}")
            # The static body stays reachable, but only behind the check.
            assert len(blocks) == 1, (name, method, blocks)
            assert re.search(r"\.(checked|live_void)\.direct", blocks[0]), (name, method, blocks)
            assert re.search(r"@py_(obj_method|func_slot)_has_native_entry\(", body)
            assert "@py_obj_load_method(" in body
            assert "py_cpy_" not in body


def test_a_constructed_receiver_keeps_the_unchecked_body(tmp_path):
    functions = dict(_functions(_emit(tmp_path, _write(
        tmp_path, "same", "def constructed():\n    return Box(3).i(1)\n"))))
    body = functions["user_main_constructed"]
    assert len(_body_calls(body, "user_main_Box_i")) == 1
    assert "@py_obj_method_has_native_entry(" not in body


_OWN = '''
class Pair:
    def one(self, k):
        return k

    @classmethod
    def made(cls, k):
        return k

    def on_self(self, k):
        return self.one(self.one(self.one(k)))

    def on_lambda(self):
        return self.one(lambda: 1)

    @classmethod
    def on_cls(cls, k):
        return cls.made(cls.made(k))
'''


def test_self_and_cls_are_looked_at_once(tmp_path):
    """A method can run on any object (``other = Pair.on_self``), so its body
    asks for the class of ``self`` before it calls a method of its own class."""
    functions = dict(_functions(_emit(tmp_path, _write(tmp_path, "same", _OWN))))
    for name, target, calls, question in (
            ("on_self", "one", 3, "py_isinstance"), ("on_cls", "made", 2, "pcc_class_mro_holds")):
        body = functions["user_main_Pair_" + name]
        blocks = _body_calls(body, "user_main_Pair_" + target)
        assert len(blocks) == calls
        assert ".checked.direct" in blocks[0], blocks
        # The argument's calls are in the arm that knows the object.
        asked = _body_calls(body, question)
        assert len(asked) == 1 and asked[0].startswith("unlikely."), asked
        assert "@py_obj_method_has_native_entry(" not in body
        # No other object reaches the body: it gets its own method.
        assert re.search(r"^unlikely\.method\." + target + r"\.checked\.live\.", body, re.M)
    body = functions["user_main_Pair_on_self"]
    assert "@.self.classes.user_main_Pair_on_self" in body
    # A lambda is lowered once, for the object's own method.
    assert _body_calls(functions["user_main_Pair_on_lambda"], "user_main_Pair_one") == []


def test_operations_on_self_look_at_its_class(tmp_path):
    """``len(self)`` and the like call the method of the class directly for its
    own objects, and do the operation on any other object."""
    source = "class Sized:\n"
    operations = (("__len__", "self", "len(self)", "py_builtin_len"), ("__neg__", "self", "-self", "py_obj_neg"),
                  ("__getitem__", "self, key", "self[1]", "py_obj_subscript"))
    for name, parameters, text, _runtime in operations:
        source += f"    def {name}({parameters}):\n        return 3\n\n"
        source += f"    def on{name}(self):\n        return {text}\n\n"
    functions = dict(_functions(_emit(tmp_path, _write(tmp_path, "same", source))))
    for name, _parameters, _text, runtime in operations:
        body = functions["user_main_Sized_on" + name]
        blocks = _body_calls(body, "user_main_Sized_" + name)
        assert len(blocks) == 1 and ".checked.direct" in blocks[0], (name, blocks)
        assert len(_body_calls(body, "py_isinstance")) == 1
        assert "@" + runtime + "(" in body, (name, body)


def test_nested_checked_calls_grow_linearly(tmp_path):
    def nested(depth):
        text = "k"
        for _ in range(depth):
            text = "box.i(" + text + ")"
        return text

    functions = dict(_functions(_emit(tmp_path, _write(tmp_path, "same", "".join(
        f"def nested_{depth}(box: Box, k: int):\n    return {nested(depth)}\n\n\n"
        for depth in (4, 8))))))
    for depth in (4, 8):
        body = functions[f"user_main_nested_{depth}"]
        # The live arm lowers nested calls without another direct arm.
        assert len(_body_calls(body, "user_main_Box_i")) == depth


@pytest.mark.parametrize("operand", ("(lambda: 1)()", "[x for x in range(3)]", "len([x for x in range(3)])"))
def test_operand_that_defines_a_function_is_lowered_once(tmp_path, operand):
    functions = dict(_functions(_emit(tmp_path, _write(
        tmp_path, "same", f"def call(box: Box):\n    return box.s({operand})\n"))))
    body = functions["user_main_call"]
    assert _body_calls(body, "user_main_Box_s") == []
    assert re.search(r"@py_obj_(load_method|getattr)", body)


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("same", "imported"))
def test_unproven_receivers_follow_the_live_object(tmp_path, threaded_pcc_runtime_archive, layout):
    runs = []
    for name, parameter, _setup, _receiver in _RECEIVERS:
        wrap = {"h": "Holder({})", "boxes": "[{}]"}.get(parameter.split(":")[0], "{}")
        for method in _RETURNS:
            for value in ("Box(3)", "Fake()", "None"):
                runs.append(f'run("{name}.{method}.{value}", {name}_{method}, {wrap.format(value)})')
    main = _FAKE + _calls() + '''
def run(label, function, value):
    # Twice: the first call records the resolution that the second one reads.
    for _ in range(2):
        try:
            print(label, function(value))
        except AttributeError as error:
            print(label, "AttributeError")


''' + "\n".join(runs) + "\n"
    _run_both(tmp_path, _write(tmp_path, layout, main), threaded_pcc_runtime_archive)


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("same", "imported"))
def test_checked_call_keeps_lookup_order_and_live_replacements(
    tmp_path, threaded_pcc_runtime_archive, layout,
):
    main = _FAKE + '''
class Sub(Box):
    def extra(self) -> int:
        return 1


class Mute:
    pass


def trace(label, value):
    print(label)
    return value


def once(box, k):
    def receiver() -> Box:
        return trace("receiver", box)
    return receiver().i(trace("argument", k))


def early(box: Box):
    r = box
    return r.i(trace("not evaluated without the method", 1))


def named(box: Box):
    r = box
    return r.i(k=5)


def nested(box: Box, other: Box):
    r = box
    return r.i(other.i(r.i(1)))


def raises(box: Box):
    r = box
    try:
        return r.i("text")
    except TypeError:
        return "TypeError"


def total(box: Box, count: int) -> int:
    r = box
    result = 0
    for index in range(count):
        result = result + r.i(index)
    return result


def lazily(box: Box):
    r = box
    for index in range(3):
        yield r.i(index)


def size(box: Box):
    return len(box)


def same(box: Box):
    return box == 3


def less(box: Box):
    return box < 3


def shadow(k):
    return "instance " + str(k)


def replacement(self, k):
    return "class " + str(k)


for value in (Box(3), Fake(), Sub(4)):
    print(once(value, 2), named(value) if not isinstance(value, Fake) else "-")
    print(nested(value, Box(10)), nested(Box(10), value), total(value, 5), list(lazily(value)))
    print(size(value), same(value), less(value))
    print(early(value))
try:
    early(Mute())
except AttributeError:
    print("AttributeError")
print(raises(Box(1)), raises(Fake()))

plain = Box(5)
shadowed = Box(6)
print(early(plain), early(shadowed))
shadowed.unrelated = 1
print(early(shadowed))
setattr(shadowed, "i", shadow)
print(early(plain), early(shadowed))
setattr(Box, "i", replacement)
print(early(plain), early(shadowed), early(Sub(7)), early(Fake()))
'''
    _run_both(tmp_path, _write(tmp_path, layout, main), threaded_pcc_runtime_archive)


@pytest.mark.integration
def test_imported_class_with_a_prepared_namespace_links(tmp_path, threaded_pcc_runtime_archive):
    """Its methods are published by other means than the ordinary adapter."""
    (tmp_path / "lib.py").write_text('''
class Meta(type):
    @classmethod
    def __prepare__(mcls, name, bases):
        return {}


class Odd(metaclass=Meta):
    def i(self, k: int) -> int:
        return k + 1

    def v(self, k: int) -> None:
        print("odd", k)
''', encoding="utf-8")
    (tmp_path / "main.py").write_text('''
from lib import Odd


def call(odd: Odd):
    r = odd
    r.v(2)
    return r.i(1)


print(call(Odd()))
print(call(Odd()))
''', encoding="utf-8")
    _run_both(tmp_path, ["main", "lib"], threaded_pcc_runtime_archive)


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("same", "imported"))
def test_operators_on_an_annotated_class_follow_the_live_object(
    tmp_path, threaded_pcc_runtime_archive, layout,
):
    names = _write(tmp_path, layout, _FAKE + '''
class Ordered:
    """Compares by value with its own kind only."""

    def __init__(self, z: int) -> None:
        self.z = z

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Ordered):
            return NotImplemented
        return self.z < other.z


class Loose:
    """Answers with values that are not a bool."""

    def __init__(self, z) -> None:
        self.z = z

    def __lt__(self, other):
        return "yes" if self.z else ""

    def __eq__(self, other):
        return [self.z]


class Unary:
    def __lt__(self) -> bool:
        return True

    def __len__(self, extra) -> int:
        return 1


class Items:
    def __init__(self, n: int) -> None:
        self.n: int = n

    def __len__(self) -> int:
        return 41

    def __getitem__(self, index: int):
        return "ab"

    def inner(self):
        return len(self[0])


class Sized:
    def __init__(self, n) -> None:
        self.n = n

    def __len__(self) -> int:
        return self.n


def size(box: Box):
    return len(box)


def items(box: Items):
    return len(box[0])


def sized(box: Sized):
    return len(box)


def equal(box: Box, other):
    return box == other


def unequal(box: Box, other):
    return box != other


def less(box: Box, other):
    return box < other


def more(box: Box, other):
    return box > other


def branch(box: Box, other):
    if box < other:
        return "below"
    return "not below"


def replaced(first, second):
    values = [Box(1), Box(2)]
    values[0] = first
    values[1] = second
    return values


def fail(self, other):
    raise KeyError("compared")


def attempt(label, function, *values):
    # Twice: the first call records the resolution that the second one reads.
    for _ in range(2):
        try:
            print(label, function(*values))
        except (TypeError, ValueError, OverflowError, KeyError) as error:
            print(label, type(error).__name__, error)


low, high = Ordered(2), Ordered(4)
for label, value in (("box", Box(3)), ("fake", Fake()), ("ordered", low), ("loose", Loose(1)),
                     ("empty", Loose(0)), ("text", "abc"), ("number", 7), ("none", None)):
    for name, function in (("==", equal), ("!=", unequal)):
        attempt(label + name + "3", function, value, 3 if label != "ordered" else low)
for label, value in (("box", Box(3)), ("fake", Fake()), ("loose", Loose(1)), ("empty", Loose(0)),
                     ("number", 7), ("unary", Unary()), ("none", None)):
    attempt(label + "<3", less, value, 3)
    attempt(label + " branch", branch, value, 3)
for name, function in (("<", less), (">", more), ("branch", branch)):
    attempt("ordered" + name, function, low, high)
    attempt("ordered reversed" + name, function, high, low)
    attempt("ordered and number" + name, function, low, 3)
    attempt("number and ordered" + name, function, 3, low)
    attempt("ordered and box" + name, function, low, Box(3))
    attempt("box and ordered" + name, function, Box(3), low)
for label, value in (("box", Box(3)), ("fake", Fake()), ("text", "abcd"), ("unary", Unary()), ("number", 7)):
    attempt("len " + label, size, value)
for value in (0, 3, True, -1, 1 << 70, -(1 << 70), 2.0, None):
    attempt("len " + repr(value), sized, Sized(value))
print(items(Items(1)), Items(1).inner(), len(Items(1)[0]), len(Items(1)))
for first, second in ((low, high), (high, low)):
    print(min(replaced(first, second)).z, max(replaced(first, second)).z,
          [value.z for value in sorted(replaced(first, second))])
setattr(Ordered, "__lt__", fail)
attempt("replaced<", less, low, high)
attempt("replaced min", min, replaced(low, high))
setattr(Box, "__len__", lambda self: 12)
attempt("replaced len", size, Box(3))
''')
    _run_both(tmp_path, names, threaded_pcc_runtime_archive)


@pytest.mark.integration
def test_private_method_of_an_annotated_receiver(tmp_path, threaded_pcc_runtime_archive):
    """``box.__hidden()`` names the method of the class it is written in."""
    (tmp_path / "main.py").write_text('''
class Safe:
    def __init__(self, code: int) -> None:
        self.code: int = code

    def __hidden(self, k: int) -> int:
        return self.code + k

    def annotated(self, other: "Safe"):
        return other.__hidden(1)

    def bare(self, other):
        return other.__hidden(2)


class Copy:
    def _Safe__hidden(self, k):
        return "copy " + str(k)


for value in (Safe(5), Copy()):
    for _ in range(2):
        print(Safe(0).annotated(value), Safe(0).bare(value))
''', encoding="utf-8")
    _run_both(tmp_path, ["main"], threaded_pcc_runtime_archive)


# One class with the protocols a statement or an operator calls by name, a
# subclass that replaces some of them, and an unrelated class.
_PROTOCOLS = '''
class Base:
    def __init__(self, n: int) -> None:
        self.n: int = n
        self.left: int = 2

    def __iter__(self) -> "Base":
        return self

    def __next__(self) -> int:
        if self.left == 0:
            raise StopIteration
        self.left = self.left - 1
        return self.n

    def __enter__(self) -> int:
        return self.n

    def __exit__(self, kind: object, value: object, trace: object) -> None:
        print("base exit")

    def __neg__(self) -> int:
        return -self.n

    def __invert__(self) -> int:
        return ~self.n

    def me(self) -> "Base":
        return self

    @staticmethod
    def fixed(k: int) -> int:
        return k + 1

    @classmethod
    def named(cls, k: int) -> str:
        return cls.__name__ + str(k)

    def __aiter__(self) -> "Base":
        return self

    async def __anext__(self) -> int:
        if self.left == 0:
            raise StopAsyncIteration
        self.left = self.left - 1
        return self.n

    async def __aenter__(self) -> int:
        return self.n

    async def __aexit__(self, kind: object, value: object, trace: object) -> None:
        print("base aexit")

    def __await__(self):
        yield
        return self.n


class Owner:
    def __init__(self, base: Base) -> None:
        self.base: Base = base


def given(value) -> Base:
    return value
'''

_PROTOCOL_VALUES = '''
class Sub(Base):
    def __iter__(self):
        return iter(["sub"])

    def __enter__(self):
        return "sub enter"

    def __neg__(self):
        return "sub neg"

    @staticmethod
    def fixed(k):
        return "sub fixed"

    def __aiter__(self):
        return Steps()


class Steps:
    def __init__(self):
        self.done = False

    async def __anext__(self):
        if self.done:
            raise StopAsyncIteration
        self.done = True
        return "step"


class Other:
    def __init__(self):
        self.pad = "pad"

    def __iter__(self):
        return iter(["other"])

    def __enter__(self):
        return "other enter"

    def __exit__(self, kind, value, trace):
        print("other exit", kind is None)
        return True

    def __neg__(self):
        return "other neg"

    def fixed(self, k):
        return "other fixed"

    def named(self, k):
        return "other named"

    def me(self):
        return self

    def __aiter__(self):
        return Steps()

    async def __aenter__(self):
        return "other aenter"

    async def __aexit__(self, kind, value, trace):
        print("other aexit")

    def __await__(self):
        yield
        return "other await"


class NoStep:
    def __aiter__(self):
        return self


VALUES = (("base", lambda: Base(5)), ("sub", lambda: Sub(6)), ("other", Other),
          ("list", lambda: [3, 4]), ("none", lambda: None))
'''


def _write_protocols(tmp_path, layout, main):
    if layout == "same":
        (tmp_path / "main.py").write_text(
            "import asyncio\n" + _PROTOCOLS + _PROTOCOL_VALUES + main, encoding="utf-8")
        return ["main"]
    (tmp_path / "lib.py").write_text(_PROTOCOLS, encoding="utf-8")
    (tmp_path / "main.py").write_text(
        "import asyncio\nfrom lib import Base, Owner, given\n" + _PROTOCOL_VALUES + main,
        encoding="utf-8")
    return ["main", "lib"]


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("same", "imported"))
def test_statements_and_class_level_methods_follow_the_live_object(
    tmp_path, threaded_pcc_runtime_archive, layout,
):
    names = _write_protocols(tmp_path, layout, '''
def loop(base: Base):
    out = []
    for item in base:
        out.append(item)
    return out


def loop_field(base):
    out = []
    owner = Owner(base)
    for item in owner.base:
        out.append(item)
    return out


def lazily(base: Base):
    for item in base:
        yield item


def loop_generator(base: Base):
    return list(lazily(base))


def loop_raises(base: Base):
    for item in base:
        raise KeyError(item)


def enter(base: Base):
    with base as value:
        return value


def enter_field(base):
    with Owner(base).base as value:
        return value


def enter_item(base):
    items: list[Base] = [base]
    with items[0] as value:
        return value


def enter_call(base):
    with given(base) as value:
        return value


def enter_method(base: Base):
    with base.me() as value:
        return value


def enter_raises(base):
    with given(base):
        raise KeyError("body")
    return "suppressed"


def enter_loop(base):
    out = []
    for step in range(3):
        with given(base) as value:
            if step == 1:
                continue
            out.append(value)
    return out


def negative(base: Base):
    return -base


def inverted(base: Base):
    return ~base


def static(base: Base):
    return base.fixed(3)


def static_field(base):
    return Owner(base).base.fixed(3)


def static_unknown(base):
    return base.fixed(3)


def bound_class(base: Base):
    return base.named(3)


def bound_class_field(base):
    return Owner(base).base.named(3)


def bound_class_unknown(base):
    return base.named(3)


for function in (loop, loop_field, loop_generator, loop_raises, enter, enter_field, enter_item,
                 enter_call, enter_method, enter_raises, enter_loop, negative, inverted, static,
                 static_field, static_unknown, bound_class, bound_class_field, bound_class_unknown):
    for label, make in VALUES:
        for _ in range(2):
            try:
                print(function.__name__, label, function(make()))
            except (TypeError, AttributeError, KeyError) as error:
                print(function.__name__, label, type(error).__name__)
print(Base.fixed(1), Base.named(1), Sub.fixed(1), Sub.named(1), Base(1).named(2), Sub(1).named(2))
''')
    _run_both(tmp_path, names, threaded_pcc_runtime_archive)


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("same", "imported"))
def test_async_statements_follow_the_live_object(tmp_path, threaded_pcc_runtime_archive, layout):
    names = _write_protocols(tmp_path, layout, '''
async def loop(base: Base):
    out = []
    async for item in base:
        out.append(item)
    return out


async def loop_field(base):
    out = []
    owner = Owner(base)
    async for item in owner.base:
        out.append(item)
    return out


async def enter(base: Base):
    async with base as value:
        return value


async def wait(base: Base):
    return await base


for function in (loop, loop_field, enter, wait):
    for label, make in VALUES + (("nostep", NoStep),):
        if function is enter and label in ("list", "none", "nostep"):
            continue
        for _ in range(2):
            try:
                print(function.__name__, label, asyncio.run(function(make())))
            except TypeError as error:
                print(function.__name__, label, "TypeError")
for make in ((lambda: [3]), (lambda: None), NoStep):
    try:
        asyncio.run(loop(make()))
    except TypeError as error:
        print(error)
''')
    _run_both(tmp_path, names, threaded_pcc_runtime_archive)


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("same", "imported"))
def test_constructor_can_return_another_object(tmp_path, threaded_pcc_runtime_archive, layout):
    """``__new__`` or a metaclass ``__call__`` chooses what a class call returns."""
    classes = '''
class Chooses:
    def __new__(cls, n: int):
        if n == 0:
            return "text"
        return super().__new__(cls)

    def __init__(self, n: int) -> None:
        self.n = n

    def upper(self) -> str:
        return "upper " + str(self.n)

    def __len__(self) -> int:
        return self.n


class Inherits(Chooses):
    pass


def make_text(cls):
    return "bound in the class body"


class Binds:
    __new__ = make_text

    def upper(self) -> str:
        return "binds"

    def __len__(self) -> int:
        return 3


class Meta(type):
    def __call__(cls, *args):
        return "from the metaclass"


class Made(metaclass=Meta):
    def upper(self) -> str:
        return "made"

    def __len__(self) -> int:
        return 1


class MadeToo(Made):
    pass
'''
    main = '''
for n in (0, 2):
    print(Chooses(n).upper(), len(Chooses(n)), Inherits(n).upper(), len(Inherits(n)))
print(Made().upper(), len(Made()))
print(MadeToo().upper(), len(MadeToo()))
print(Binds().upper(), len(Binds()))
'''
    if layout == "same":
        (tmp_path / "main.py").write_text(classes + main, encoding="utf-8")
        names = ["main"]
    else:
        (tmp_path / "lib.py").write_text(classes, encoding="utf-8")
        (tmp_path / "main.py").write_text(
            "import lib\nfrom lib import Binds, Chooses, Inherits, Made, MadeToo\n" + main + '''
for n in (0, 2):
    print(lib.Chooses(n).upper(), len(lib.Inherits(n)))
print(lib.Made().upper(), len(lib.MadeToo()), lib.Binds().upper())
''', encoding="utf-8")
        names = ["main", "lib"]
    _run_both(tmp_path, names, threaded_pcc_runtime_archive)


def test_unary_operator_without_a_proven_class_compiles(tmp_path):
    """The operator goes to the runtime protocol, not to the hinted body."""
    names = _write_protocols(tmp_path, "same", '''
def inverted(base: Base):
    return ~base


def constructed():
    return ~Base(3)
''')
    functions = dict(_functions(_emit(tmp_path, names)))
    target = "user_main_Base___invert__"
    assert not _body_calls(functions["user_main_inverted"], target)
    assert _body_calls(functions["user_main_constructed"], target)
