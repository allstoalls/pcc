"""str special methods are native members of the str type.

``vars(str)`` holds the special methods of Basic customization, Emulating
container types and Emulating numeric types (Language Reference 3.3.1,
3.3.7, 3.3.8; Library Reference "Text Sequence Type -- str" and
"printf-style String Formatting"): ``__add__``, ``__mul__``, ``__rmul__``,
``__mod__``, ``__rmod__``, the rich comparisons, ``__hash__``, ``__len__``,
``__contains__``, ``__getitem__``, ``__iter__``, ``__repr__``,
``__str__``, ``__format__`` and ``__getnewargs__``. CPython makes the
first group slot wrappers ("descriptor '__add__' requires a 'str' object
but received a 'int'") and ``__format__``/``__getnewargs__`` method
descriptors ("descriptor '__format__' for 'str' objects doesn't apply to a
'bytes' object").

pcc installs them in the str type object's namespace (py_str_accessors
operations 47-65, py_class._str_type_fill), so ``str.__add__(a, b)``,
``"a".__add__(b)``, ``getattr("a", "__add__")`` and a str subclass's MRO
lookup reach one implementation that computes on the exact str the
receiver holds. The operators read a str subclass operand by its value:
``"a" + S("b")``, ``S("b") in "abc"``, ``"-".join([S("a")])``; a non-str
needle raises ``'in <string>' requires string as left operand`` and a
non-str right operand of ``+`` ``can only concatenate str``. The program
exercises these shapes; the compiled program must print exactly what
CPython prints.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from pcc.frontends.python.codegen.unary_call_lowering import NATIVE_STR_TYPE_MEMBERS
from tests.python.test_text_type_members import REPO_ROOT, _run_cpython, _run_pcc


PROGRAM = '''\
class S(str):
    pass


class T(str):
    def __add__(self, other):
        return "T+" + str.__add__(self, other)


def show(label, thunk):
    try:
        value = thunk()
        print(label, type(value).__name__, repr(value))
    except Exception as exc:
        print(label, type(exc).__name__, exc)


def dunders():
    s = S("ab")
    show("add", lambda: str.__add__("a", "b"))
    show("add-sub", lambda: str.__add__(s, S("c")))
    show("add-bound", lambda: "a".__add__("b"))
    show("add-getattr", lambda: getattr("a", "__add__")("z"))
    show("add-int", lambda: str.__add__("a", 1))
    show("add-recv", lambda: str.__add__(1, "a"))
    show("mul", lambda: str.__mul__("ab", 3))
    show("mul-neg", lambda: "ab".__mul__(-1))
    show("mul-str", lambda: str.__mul__("ab", "x"))
    show("mul-sub", lambda: s.__mul__(2))
    show("rmul", lambda: str.__rmul__("ab", 2))
    show("rmul-bound", lambda: "x".__rmul__(True))
    show("mod", lambda: str.__mod__("%d-%s", (5, "x")))
    show("mod-one", lambda: "a%sb".__mod__(7))
    show("mod-err", lambda: str.__mod__("a", 1))
    show("mod-sub", lambda: S("<%s>").__mod__("q"))
    show("rmod", lambda: str.__rmod__("x", "%s!"))
    show("rmod-ni", lambda: "%s".__rmod__(5))
    show("eq", lambda: str.__eq__("a", "a"))
    show("eq-ni", lambda: "a".__eq__(1))
    show("ne", lambda: str.__ne__("a", "b"))
    show("ne-ni", lambda: str.__ne__("a", 2))
    show("lt", lambda: str.__lt__("a", "b"))
    show("le", lambda: "b".__le__("a"))
    show("gt", lambda: getattr("b", "__gt__")("a"))
    show("ge", lambda: s.__ge__("ab"))
    show("lt-ni", lambda: "a".__lt__(None))
    show("hash", lambda: str.__hash__("abc") == hash("abc"))
    show("hash-sub", lambda: s.__hash__() == hash("ab"))
    show("len", lambda: str.__len__("abcd"))
    show("len-sub", lambda: s.__len__())
    show("contains", lambda: str.__contains__("abc", "b"))
    show("contains-no", lambda: "abc".__contains__("z"))
    show("contains-int", lambda: "abc".__contains__(1))
    show("contains-sub", lambda: s.__contains__(S("a")))
    show("getitem", lambda: str.__getitem__("abc", 1))
    show("getitem-neg", lambda: "abc".__getitem__(-1))
    show("getitem-slice", lambda: "abcdef".__getitem__(slice(1, 5, 2)))
    show("getitem-range", lambda: "abc".__getitem__(9))
    show("getitem-str", lambda: "abc".__getitem__("x"))
    show("getitem-sub", lambda: s.__getitem__(0))
    show("repr", lambda: str.__repr__("a'b"))
    show("repr-sub", lambda: str.__repr__(s))
    show("str", lambda: str.__str__("abc"))
    show("str-sub", lambda: str.__str__(s))
    show("format", lambda: str.__format__("ab", ">4"))
    show("format-empty", lambda: "ab".__format__(""))
    show("format-int", lambda: "ab".__format__(5))
    show("format-sub", lambda: s.__format__("^6"))
    show("getnewargs", lambda: str.__getnewargs__("ab"))
    show("getnewargs-sub", lambda: s.__getnewargs__())
    show("iter", lambda: list(str.__iter__("abc")))
    show("override", lambda: T("q") + "r")
    show("override-base", lambda: str.__add__(T("q"), "r"))
    for name in ("__add__", "__mul__", "__rmul__", "__mod__", "__rmod__", "__eq__", "__ne__",
                 "__lt__", "__le__", "__gt__", "__ge__", "__contains__", "__getitem__"):
        show("recv " + name, lambda: getattr(str, name)(1, "a"))
    for name in ("__hash__", "__len__", "__repr__", "__str__", "__iter__", "__getnewargs__"):
        show("recv " + name, lambda: getattr(str, name)(2.5))
    show("recv __format__", lambda: str.__format__(b"x", ""))
    show("recv-none", lambda: str.__len__(None))
    print(S("a") + "b", "a" + S("b"), S("ab") * 2, 2 * S("ab"), S("%s") % 5)
    print(S("a") == "a", "a" < S("b"), hash(S("x")) == hash("x"), len(S("abc")), "b" in S("abc"))
    print(S("abc")[1], repr(S("a")), str(S("a")), format(S("a"), ">3"), list(S("ab")))
    print([getattr(str, n).__name__ for n in ("__add__", "__mul__", "__len__", "__getnewargs__", "__iter__")])



class R(str):
    def __radd__(self, other):
        return "R+" + other


class E(str):
    def __eq__(self, other):
        return True


class L(str):
    def __len__(self):
        return 99

    def __getitem__(self, key):
        return "item"


def operators():
    a: object = "abc"
    show("in-int", lambda: 1 in a)
    show("in-none", lambda: None in "abc")
    show("in-sub", lambda: S("b") in "abc")
    show("in-sub-container", lambda: "b" in S("abc"))
    show("add-int", lambda: a + 1)
    show("add-sub-right", lambda: "a" + S("b"))
    show("add-radd", lambda: "a" + R("b"))
    show("add-sub-int", lambda: S("a") + 1)
    show("add-plain", lambda: "x" + "y")
    show("mod-sub-right", lambda: "%s|%r" % (S("x"), S("y")))
    show("mod-sub-arg", lambda: "<%s>" % S("z"))
    show("cmp", lambda: ("a" < S("b"), S("b") > "a", S("a") == S("a"), S("a") != "b", S("a") <= "a"))
    show("cmp-int", lambda: S("a") < 1)
    show("sorted", lambda: sorted([S("b"), "c", S("a")]))
    show("max", lambda: max([S("b"), "a"]))
    show("dict", lambda: {S("k"): 1}["k"])
    show("set", lambda: S("k") in {"k"})
    show("eq-override", lambda: E("a") == "zzz")
    show("hash-override", lambda: hash(E("a")))
    show("len-override", lambda: (len(L("abc")), L("abc")[0], str.__len__(L("abc")), str.__getitem__(L("abc"), 0)))
    show("fstr", lambda: f"{S('q')}-{S('w')!r}-{S('e'):>3}")
    show("join", lambda: "-".join([S("a"), S("b")]))
    show("upper", lambda: S("ab").upper())
    show("bool", lambda: (bool(S("")), bool(S("x"))))
    show("iter", lambda: [c for c in S("xy")])
    show("mul", lambda: (S("ab") * 2, 3 * S("c"), S("x") * True))
    show("index", lambda: (S("abc")[0], S("abc")[-1:], "abc"[S("x").__len__()]))
    show("str-dunder-exact", lambda: type(str.__str__(S("a"))).__name__)
    show("repr-dunder", lambda: (repr("x"), "x".__repr__(), S("x").__repr__()))
    show("hash-eq", lambda: hash(S("abc")) == hash("abc") == "abc".__hash__())
    show("format-dunder", lambda: ("x".__format__("<3") + "|", S("y").__format__("")))
    show("getnewargs", lambda: S("x").__getnewargs__() == ("x",))
    show("eq-direct", lambda: ("a".__eq__(S("a")), S("a").__ne__("a"), "b".__lt__(S("c"))))



dunders()
operators()
'''


def _runtime_special_names():
    source = (REPO_ROOT / "pcc/runtime/py/py_str_accessors.py").read_text(encoding="utf-8")
    body = source.split("def _special_member_name(operation: int):", 1)[1].split("\ndef ", 1)[0]
    table = "".join(re.findall(r'"([^"]*)"', body.split("table = cstr(", 1)[1].split(")", 1)[0]))
    return [name for name in table.split("\\x00") if name]


def test_every_str_special_member_is_installed_and_compiled():
    """Each special operation names a member the str namespace lists and the
    codegen routes ``str.NAME(...)`` to; ``__len__`` keeps its descriptor."""
    names = _runtime_special_names()
    assert len(names) == len(set(names)) == 19
    dunders = {name for name in NATIVE_STR_TYPE_MEMBERS if name.startswith("__")}
    assert dunders == set(names) | {"__len__"}


@pytest.mark.pcc_gate(probe="self_backend")
def test_str_special_members_match_cpython(tmp_path: Path):
    source = tmp_path / "str_dunders.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = _run_cpython(source)
    assert "add-recv TypeError descriptor '__add__' requires a 'str' object but received a 'int'" in expected
    assert "recv __format__ TypeError descriptor '__format__' for 'str' objects doesn't apply to a 'bytes' object" in expected
    assert "in-int TypeError 'in <string>' requires string as left operand, not int" in expected
    assert "join str 'a-b'" in expected
    assert _run_pcc(source, tmp_path) == expected
