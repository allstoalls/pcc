"""symtable: the compiler's tables of names, and the errors of the call."""

import symtable

SOURCES = (
    "",
    "import a.b, c as d\nfrom e import f as g\nx: int = 1\ny: str\nprint(x)\n",
    "def f(a, /, b=1, *c, d, e=2, **g):\n    global h\n    h = i = a\n    return [j for j in b if j is i]\n",
    "def f():\n    x = 1\n    def g():\n        nonlocal x\n        x += 1\n        def h():\n            return x\n        return h\n",
    "class A(B, metaclass=M):\n    x = 1\n    __y = 2\n    def f(self):\n        self.__y = __z = super().f\n        return __class__\n",
    "def f[T: int = str, *U, **P](a: T, *b: U) -> P:\n    v: T = a\n    return lambda k: (k, v, T)\n",
    "class C[T](Base[T]):\n    x: T\n    y = T\n    def m[Q](self, z: Q): return z, x\n",
    "type A[T: B] = dict[T, C]\ntype D = A[int]\n",
    "x = [a for a in b for c in a if (d := c)]\ny = {k: v for k, v in x}\nz = (i for i in {j for j in y})\n",
    "async def f():\n    async with a as b, c as (d, e):\n        async for g in b: yield [await h async for h in g]\n",
    "match a:\n    case {'x': b, **c} | [b, *c]: d = b\n    case P(e=f) if f: del f\n",
    "try:\n    pass\nexcept* A as e:\n    import x\n    del x, e\n",
    "class C:\n    global g\n    def g(self): pass\n    [g for i in (1, 2)]\n    h = lambda: h\n",
    "from __future__ import annotations\ndef f(a: b): c: d = a\nclass E:\n    e: f\n",
    "if x:\n    y: int\n    z: str = 1\n",
)
ERRORS = (
    "def f(a, a): pass", "def f():\n    x = 1\n    global x", "nonlocal x", "def f():\n    nonlocal q",
    "def f(x):\n    global x", "x = (", "class A:\n    [y := 1 for y in z]", "def f[T, T](): pass", "a b",
)
QUESTIONS = (
    "is_global", "is_nonlocal", "is_local", "is_referenced", "is_parameter", "is_type_parameter", "is_declared_global",
    "is_annotated", "is_free", "is_free_class", "is_imported", "is_assigned", "is_comp_iter", "is_comp_cell",
    "is_namespace",
)


def show(table, depth=1):
    print("  " * depth, table.get_type(), table.get_name(), table.get_lineno(), table.is_optimized(), table.is_nested(),
          table.has_children(), [child.get_name() for child in table.get_children()])
    if isinstance(table, symtable.Function):
        print("  " * depth, "function", table.get_parameters(), sorted(table.get_locals()), sorted(table.get_globals()),
              sorted(table.get_nonlocals()), sorted(table.get_frees()), sorted(table.get_cells()))
    for name in sorted(table.get_identifiers()):
        symbol = table.lookup(name)
        assert symbol.get_name() == name
        print("  " * depth, name, [question[3:] for question in QUESTIONS if getattr(symbol, question)()],
              [space.get_name() for space in symbol.get_namespaces()])
    for child in table.get_children():
        show(child, depth + 1)


for source in SOURCES:
    print(repr(source))
    show(symtable.symtable(source, "<table>", "exec"))
show(symtable.symtable("[a for a in b] + c", "<table>", "eval"))
show(symtable.symtable(b"# coding: latin-1\nd = '\xe9'", b"<table>", "single"))
table = symtable.symtable("def f(): pass\nf = 1", "?", "exec")
print(repr(table), repr(table.lookup("f"))[:12], table.lookup("f").get_namespace())
print(repr(symtable.symtable("def f(a): pass", "?", "exec").get_children()[-1].lookup("a")))
for source in ERRORS:
    try:
        symtable.symtable(source, "<table>", "exec")
    except SyntaxError as error:
        print(type(error).__name__, error.msg, error.filename, error.lineno, error.offset, error.end_lineno, error.end_offset)
for arguments in ((), ("a",), ("a", "b", 5), ("a", "b", "file"), (5, "b", "exec"), ("a", 5, "exec"), ("\0", "b", "exec")):
    try:
        symtable.symtable(*arguments)
    except (SyntaxError, TypeError, ValueError) as error:
        print(type(error).__name__, error)
