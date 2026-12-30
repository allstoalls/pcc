"""``sep.join(x)`` calls the join itself whatever ``x`` is, and raises CPython's errors."""

from pcc.frontends.python.codegen.text_method_contract import text_method_operands_proven
from pcc.frontends.python.py_ast import Attr, Call, DynType, Name, SourceSpan, StrLit, StrType
from tests.python.cpython_comparison import run_both

SOURCE = '''
class Text(str): pass
class Items(list):
    def __iter__(self): return iter(("from", "iter"))
class Old:
    def __getitem__(self, i):
        if i > 2: raise IndexError
        return str(i)
class Broken:
    def __iter__(self): return self
    def __next__(self): raise ValueError("no more")
class Wrong:
    def __iter__(self): return 5
def gen(n):
    for i in range(n): yield str(i)
def join(x): return ", ".join(x)
def named(sep, x): return sep.join(x)
def typed(sep: str, x): return sep.join(x)
values = [
    ["a"], ["a", "b", "c"], (), ("x",), ("x", "y"), "word", {"k": 1, "l": 2}, {"one"}, gen(4), iter(["p", "q"]),
    map(str, range(3)), reversed(["1", "2"]), Items(["not", "these"]), Old(), [Text("t"), "u"], (Text("t"),),
    b"ab", None, 5, 1.5, object, ["a", 1], ("a", None), [b"x"], gen, Broken(), Wrong(), range(2), [["n"]], {"k": 1}.items(),
]
for call in (join, lambda x: named("-", x), lambda x: typed("+", x), lambda x: named(Text("="), x)):
    for value in values[:8] + values[12:]:
        try: print(repr(call(value)))
        except (TypeError, ValueError) as e: print(type(e).__name__, e)
for value in (gen(4), iter(["p", "q"]), map(str, range(3)), reversed(["1", "2"])):
    print(join(value), repr(join(value)))
only = "".join(["one", "object"]); print("".join([only]) is only, "".join((only,)) is only)
print(type(typed("+", [Text("t")])), type("".join([Text("t")])))
'''


def test_joins_answer_as_cpython(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, SOURCE)


def test_no_operand_of_a_str_join_needs_the_member():
    span, dyn = SourceSpan("x.py", 1, 0, 1, 1), DynType(name="dyn")
    receiver = StrLit(span, StrType(name="str"), ",")
    call = Call(span=span, ty=dyn, func=Attr(span=span, ty=dyn, obj=receiver, name="join"), args=(Name(span=span, ty=dyn, ident="x"),))
    assert text_method_operands_proven(call, "str")
    assert not text_method_operands_proven(call, "bytes")
