"""CPython's ast module over pcc's parser: trees read, printed, changed and compiled."""
import ast
import copy
import pickle

SOURCE = '''\
from __future__ import annotations
import os.path as p, sys
from . import x as y, z

@decorator(1, *a, k=2, **b)
class C[T: int = str, *Ts, **P](Base, metaclass=M):
    """A class."""
    a: int = 1
    (b): str
    def f(self, /, x, y=2, *args: int, z, w=3, **kwargs) -> "C":
        global g; nonlocal h
        return lambda *a, b=1: (yield)
    async def g(self):
        async with a as b, c: await d
        async for i in j: continue
        else: pass
        return [i async for i in j if i if j]

type Alias[T] = list[T]
for (i, *j) in enumerate(x[1:2, ::3, ...]):
    if not i and j or k: break
    elif i < 1 <= j != k is not l not in m: del a, b.c, d[0]
    else: raise E from None
while (n := next(it)) and -n ** ~2 // 3 @ 4 % 5: n += 1.5j; assert n, "no"
try: print(f"{a!r:>{w}} {b=} {{}}", t"{x:.2f}{y!s}", rb"\\x00\\xff", 'it\\'s', 1e400, 10**1)
except (A, B) as e: ...
except: raise
else: pass
finally: {**a, "b": 1, 2: {3, 4}, (): []}
try: pass
except* A: pass
with open(a) as f, g: x = y = z,
match a, b:
    case [1, -2.5, 1+2j, "s", None, *rest] | {"k": v, **kw}: pass
    case C(1, x=A.b) as d if d: pass
    case _: pass
{k: v for k, v in a}; {k for k in b}; (k for k in c); a if b else c
'''
tree = ast.parse(SOURCE)
print(ast.dump(tree, include_attributes=True))
print(ast.dump(tree, indent=1, show_empty=True)[:3000])
text = ast.unparse(tree)
print(text)
print(ast.dump(ast.parse(text)) == ast.dump(tree), ast.compare(tree, ast.parse(SOURCE), compare_attributes=True))
print(repr(tree), repr(tree.body[-1]))
print(ast.get_source_segment(SOURCE, tree.body[3].body[1]), ast.get_docstring(tree.body[3]))

# Nodes.
name = ast.Name("a", ctx=ast.Store(), lineno=1)
print(name, name.lineno, name.end_lineno, ast.Name("a").ctx, ast.List().elts, ast.FunctionDef.__doc__)
print(ast.Constant.__match_args__, ast.Constant._field_types, ast.arguments._field_types["kw_defaults"], ast.AST)
print(isinstance(name, ast.expr), ast.stmt._attributes, ast.Name.__module__, vars(ast.Constant(1)))
print(ast.parse("a").body[0].value.ctx is ast.Name("b").ctx)
for make in (lambda: ast.Name(), lambda: ast.Name(1, 2, 3), lambda: ast.Name("a", id="b"), lambda: ast.BinOp(op=1),
             lambda: ast.Name("a", b=1), lambda: ast.Import(), lambda: ast.Global(), lambda: ast.MatchClass()):
    try:
        print(make())
    except TypeError as error:
        print(error)
again = pickle.loads(pickle.dumps(tree)), copy.deepcopy(tree), copy.copy(tree.body[0])
print([ast.dump(one, include_attributes=True) == ast.dump(tree, include_attributes=True) for one in again[:2]])
print(copy.replace(name, id="c").id, ast.dump(again[2]))


class Own(ast.AST):
    _fields = "x", "y"
    _attributes = "z",


print(Own(1, y=[Own(2, 3, z=4)]), Own().__dict__)
match name:
    case ast.Name(id, ast.Store()):
        print("matched", id)


# Visitors, and trees that run.
class Swap(ast.NodeTransformer):
    def visit_Name(self, node):
        return ast.copy_location(ast.Constant(20), node) if node.id == "x" else node

    def visit_Expr(self, node):
        self.generic_visit(node)
        return [node, ast.Pass(lineno=1, col_offset=0)]


class Names(ast.NodeVisitor):
    found = []

    def visit_Name(self, node):
        self.found.append((node.id, type(node.ctx).__name__))


changed = Swap().visit(ast.parse("print(x + 1, [x for y in 'ab'])\ndef f(x=x): return x\nprint(f())"))
Names().visit(changed)
print(Names.found, ast.unparse(changed))
exec(compile(changed, "<changed>", "exec"))
expression = ast.Expression(ast.BinOp(ast.Constant(6), ast.Mult(), ast.Constant(7)))
print(eval(compile(ast.fix_missing_locations(expression), "<made>", "eval")))
call = ast.Interactive([ast.Expr(ast.Tuple([ast.Constant((1, frozenset([2]))), ast.Constant(...)], ast.Load()))])
exec(compile(ast.fix_missing_locations(call), "<made>", "single"))
function = ast.parse("def f():\n    'doc'\n    assert 0\n    return __debug__\n")
for optimize in 0, 1, 2:
    names = {}
    exec(compile(function, "<f>", "exec", optimize=optimize), names)
    try:
        print(names["f"].__doc__, names["f"]())
    except AssertionError:
        print(names["f"].__doc__, "assertion")
ast.increment_lineno(function, 10)
print(compile(function, "<f>", "exec").co_consts[0].co_firstlineno, [type(n).__name__ for n in ast.walk(function)])

# Trees that compile() refuses.
at = dict(lineno=1, col_offset=0)
for mode, bad in [
    ("exec", ast.Expression(ast.Constant(1, **at))), ("eval", ast.Module([])), ("exec", ast.Module([ast.Pass()])),
    ("exec", ast.Module([None])), ("exec", ast.Module(3)), ("exec", ast.Module([ast.Constant(1, **at)])),
    ("eval", ast.Expression(ast.Name("None", **at))), ("eval", ast.Expression(ast.Name(3, **at))),
    ("eval", ast.Expression(ast.Name("a", ast.Store(), **at))), ("eval", ast.Expression(ast.Constant([1], **at))),
    ("eval", ast.Expression(ast.BoolOp(ast.And(), [], **at))), ("exec", ast.Module([ast.If(ast.Constant(1, **at), **at)])),
    ("eval", ast.Expression(ast.UnaryOp(5, ast.Constant(1, **at), **at))), ("eval", ast.Expression(None)),
    ("exec", ast.Module([ast.Assign([ast.Constant(1, **at)], ast.Constant(1, **at), **at)])),
    ("eval", ast.Expression(ast.Constant(1, lineno=2, col_offset=0, end_lineno=1))),
    ("eval", ast.Expression(ast.Constant(1, lineno="1", col_offset=0))),
    ("exec", ast.Module([ast.Try([ast.Pass(**at)], **at)])), ("exec", ast.Module([ast.Return(**at)])),
]:
    try:
        print(compile(bad, "<bad>", mode))
    except (TypeError, ValueError, SyntaxError) as error:
        print(type(error).__name__, error)

# Options of parse().
COMMENTS = "def f(a, # type: int\n      b): # type: (...) -> str\n    x = [] # type: List[int]\n    return x # type: ignore[y]\n"
commented = ast.parse(COMMENTS, type_comments=True)
print(ast.dump(commented))
print(ast.dump(ast.parse("(int, *str, **Any) -> List[int]", mode="func_type")))
print(ast.dump(ast.parse("x = '%s-%5.2r' % (a, b), __debug__", optimize=1)))
print(ast.dump(ast.parse("def f():\n  'doc'\n  'text'", optimize=2)))
for version, source in ((3, 7), "(a := 1)"), (9, "match a:\n case 1: pass"), ((3, 13), "t'a'"), ((3, 10), "type A = 1"), ((3, 15), "x: int"):
    try:
        print(ast.dump(ast.parse(source, feature_version=version)))
    except SyntaxError as error:
        print(error, error.lineno, error.offset)
try:
    ast.parse("1", feature_version=(2, 7))
except ValueError as error:
    print(error)

for literal in "[1, -2.5, 'a' 'b', b'c', (None, True), {1: {2}}, 1+2j, set()]", " 1", "'\\N{DIGIT ONE}'", "a", "1 + 1", "f'a'", "(", "-'a'":
    try:
        print(ast.literal_eval(literal))
    except (ValueError, SyntaxError) as error:
        print(type(error).__name__, error)
print(ast.literal_eval(ast.parse("{1: [2]}", mode="eval")))
