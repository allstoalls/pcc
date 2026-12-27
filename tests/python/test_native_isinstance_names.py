"""isinstance with a tuple display of names asks the runtime for all of them at once, without a tuple."""

import re
import subprocess
import sys

PROGRAM = '''
import gc


class Token:
    pass


class Child(Token):
    pass


class Other:
    pass


class Text(str):
    pass


NAMED = (bytes, Text)


class Table:
    Inner = Other
    pair = (Other, int)


class Loud(type):
    """Says that it is asked, and gives its classes other names meanwhile."""

    def __instancecheck__(cls, value):
        print("asked", cls.__name__, type(value).__name__)
        global Changed
        Changed = Other
        gc.collect()
        return cls.answer


class No(metaclass=Loud):
    answer = False


class Yes(metaclass=Loud):
    answer = 7


class Wrong(type):
    def __instancecheck__(cls, value):
        raise ValueError("asked")


class Raises(metaclass=Wrong):
    pass


class Ends(type):
    """Takes the last name from the class that is asked next."""

    def __instancecheck__(cls, value):
        global Last
        Last = None
        gc.collect()
        return False


class First(metaclass=Ends):
    pass


class Last:
    pass


Changed = Token


def said(ask):
    try:
        return ask()
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


def names(value):
    return [
        isinstance(value, (Token, Other)), isinstance(value, (Other, Child)), isinstance(value, (Text, Token, Other)),
        isinstance(value, Token), isinstance(value, (Table.Inner, Table.pair)), isinstance(value, NAMED), isinstance(value, (NAMED, Token)),
    ]


def local(value):
    other = value
    if isinstance(other, (Token, Text)):
        other = 1
    elif isinstance(other, Other):
        other = "other"
    return other


def given(value, kind, *kinds):
    return isinstance(value, (Token, kind)), said(lambda: isinstance(value, (Token, kinds))), isinstance(value, kind)


def missing(value):
    return isinstance(value, (Token, Nowhere))


def ordered(value):
    return isinstance(value, (No, Changed, Yes, Raises))


def raised(value):
    return isinstance(value, (Token, Raises))


def ended(value):
    return isinstance(value, (First, Last))


def one(value):
    return isinstance(value, Raises)


def wrong(value):
    return isinstance(value, (Token, NAMED, local))


def moved(value):
    """The name that is tested is bound again while a class is asked."""
    return isinstance(value, (No, Token)), value


class Holder:
    kind = Other

    def holds(self, value):
        return isinstance(value, (self.kind, Text)), isinstance(self, (Holder, Text)), isinstance(value, self.kind)


def rounds(count):
    values = [Child(), Other(), Text("a"), 1, None, "b", 2.5]
    found = [0, 0]
    for turn in range(count):
        value = values[turn % 7]
        if isinstance(value, (Token, Other)):
            found[0] += 1
        elif isinstance(value, (Text, int)):
            found[1] += 1
    return found


for value in [Token(), Child(), Other(), Text("a"), "a", b"a", 1, True, None, 1.5, 2**80, Token, [], (), {}]:
    print(type(value).__name__, names(value), type(local(value)).__name__, given(value, Other, Token, str), Holder().holds(value))
print(ordered(3), Changed is Other, ordered(Token()))
for ask in (missing, raised, one, wrong, ended):
    print(ask.__name__, said(lambda: ask(5)), said(lambda: ask(Token())), said(lambda: ask(Raises)))
Last = Other
print(ended(Other()), Last, moved(Token)[0], moved(Child())[0])
print(rounds(700))
if hasattr(__import__("sys"), "getrefcount"):
    import sys
    before = [sys.getrefcount(kind) for kind in (Token, Other, Text)]
    rounds(7000)
    for turn in range(200):
        said(lambda: raised(5))
        said(lambda: missing(5))
        said(lambda: wrong(5))
    print([abs(sys.getrefcount(kind) - old) < 20 for kind, old in zip((Token, Other, Text), before)])
'''


def test_it_answers_as_cpython_does(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source, native = tmp_path / "names.py", tmp_path / "names"
    source.write_text(PROGRAM, encoding="utf-8")
    compile_python(str(source), str(native), backend="self", ir_scaffold_mode="on")
    wanted = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=30)
    assert wanted.returncode == 0, wanted.stderr
    ran = subprocess.run([str(native)], capture_output=True, text=True, timeout=30)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, wanted.stdout, "")


def test_no_tuple_is_made_for_the_names(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source, text = tmp_path / "names.py", tmp_path / "names.ll"
    source.write_text(PROGRAM, encoding="utf-8")
    compile_python(str(source), str(text), backend="self", emit_llvm_only=True)
    bodies = dict(re.findall(r"^define [^\n]*@user_names_(\w+)\((.*?^)}", text.read_text("utf-8"), re.M | re.S))
    for name, asked in {"names": 7, "local": 2, "one": 1, "ordered": 1, "missing": 1}.items():
        assert "@py_tuple_new(" not in bodies[name], name
        assert len(re.findall(r"@py_obj_isinstance(?:_any)?\(", bodies[name])) == asked, name
