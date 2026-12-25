"""Functions and generators of source that exec() runs, as programs see them:
their code, their names, and the builtins that look at who calls them."""
import inspect
import sys
import types

space = {"__name__": "source", "sys": sys}
exec('''
def plain(a, /, b=1, *c, d, **e):
    """Text."""
    x = a
    return x

def numbers(count):
    for index in range(count):
        yield index

class Holder:
    def items(self):
        yield 1
    async def wait(self):
        return 2

async def later():
    yield 3
''', space)
plain, numbers, later = space["plain"], space["numbers"], space["later"]

code = plain.__code__
print(isinstance(code, types.CodeType), code is plain.__code__, code.co_name, code.co_varnames, code.co_firstlineno)
print(code.co_argcount, code.co_posonlyargcount, code.co_kwonlyargcount, code.co_nlocals, code.co_consts[0])
print(inspect.signature(plain), inspect.getdoc(plain), code.replace(co_name="other").co_name)
print([inspect.isgeneratorfunction(f) for f in (plain, numbers, later, space["Holder"].wait)])
print([inspect.iscoroutinefunction(f) for f in (plain, numbers, later, space["Holder"].wait)])
print([inspect.isasyncgenfunction(f) for f in (plain, numbers, later, space["Holder"].wait)])


def shown(value):
    print(repr(value).partition(" at 0x")[0], value.__name__, value.__qualname__)


values = numbers(2)
shown(values)
print(values.gi_code.co_name, values.gi_code.co_varnames, values.gi_code.co_firstlineno, next(values), next(values))
print(next(values, None), values.__name__, values.gi_frame)
shown(space["Holder"]().items())
waits = space["Holder"]().wait()
shown(waits)
print(waits.cr_code.co_name)
waits.close()
shown(later())
print(later().ag_code is later.__code__)
shown(eval("(x for x in [1])"))
kept = numbers(1)
del space["numbers"], numbers
exec("def numbers(count, other): yield other", space)
shown(kept)
shown(space["numbers"](1, 2))

# Builtins that read their caller are builtin functions, also as values.
exec('''
print(type(eval) is type(len), repr(globals), locals.__name__, vars is vars, super is super)
g = globals
print(g is globals, "g" in g())

def f(a):
    b = 2
    l = locals
    e = eval
    print(sorted(l()), e("a + b"))
    exec("print(a, b)")
    print([sorted(l()) for i in range(1)], [sorted(locals()) for i in range(1)], [e("i + a") for i in range(2)])
    print(sorted((vars)()), sorted((dir)()), (vars)(C)["y"])

class C: y = 1

f(1)
print(list(map(eval, ["g is globals", "1 + 1"])))
print(type(*["Q", (), {}]).__module__)

# The variables of a comprehension are in the frame while it runs.
def names(frame):
    return sorted(frame.f_locals)

def nested():
    a = 1
    found = [names(sys._getframe()) for i in range(1)]
    found += [[names(sys._getframe()) for j in range(1)] for i in range(1)]
    found += [(lambda: i, names(sys._getframe()))[1] for i in range(1)]
    found.append(names(sys._getframe()))
    frame = sys._getframe()
    x = [(frame.f_locals.__setitem__("i", 7), i)[1] for i in range(1)]
    i = 3
    y = [(frame.f_locals["i"], i) for i in range(1)]
    return found, x, y, frame.f_locals.get("i")

print(nested())
print([sorted(sys._getframe().f_locals) for i in range(1)], [sorted(locals()) for z in range(1)])
''', {"__name__": "source", "sys": sys})

# Closures: cells that share their variable, and exec() with a closure.
import types

names = {}
exec('''
def outer(a, b=2):
    def inner():
        return a, later
    def change(value):
        nonlocal a
        a = value
    first = inner.__closure__
    later = b
    return inner, change, first
inner, change, first = outer(1)
''', names)
inner, change, first = names["inner"], names["change"], names["first"]
print(names["outer"].__closure__, inner.__code__.co_freevars, [cell.cell_contents for cell in change.__closure__])
change("new")
print(inner(), change.__closure__[0].cell_contents, type(change.__closure__[0]) is types.CellType, len(first))
change.__closure__[0].cell_contents = "set"
print(inner())
cells = types.CellType([]), types.CellType(5)
code = compile("def outer():\n def inner():\n  nonlocal b\n  a.append(b); b += 1\n a = b = 0\n return inner", "<c>", "exec")
exec(code, names)
code = names["outer"]().__code__
exec(code, {}, {}, closure=cells)
exec(code, {}, closure=cells)
print(cells[0].cell_contents, cells[1].cell_contents)
for closure in None, (), cells[:1], list(cells), (1, 2):
    try:
        exec(code, {}, closure=closure)
    except TypeError as error:
        print(error)

# Cells of variables without a value.
exec('''
def outer():
    def read():
        return x
    cell = read.__closure__[0]
    try:
        print(cell.cell_contents)
    except ValueError as error:
        print("empty", error)
    print(cell == types.CellType(), repr(cell).startswith("<cell at"))
    try:
        read()
    except NameError as error:
        print(error)
    x = 1
    print(read(), read.__closure__[0].cell_contents, cell.cell_contents)
    del read.__closure__[0].cell_contents
    try:
        print(read())
    except NameError as error:
        print(error)
    try:
        print(x)
    except NameError as error:
        print(error)
    read.__closure__[0].cell_contents = 5
    print(x, read(), read.__closure__[0] is read.__closure__[0], read.__closure__[0] == read.__closure__[0])
    return read
outer()
''', {"types": types})
exec("def outer():\n    x = 1\n    def inner():\n        nonlocal x\n        print(x)\n        x = 8\n    return inner\n", names)
inner = names["outer"]().__code__
for cell in (types.CellType(3), types.CellType()):
    try:
        exec(inner, {}, closure=(cell,))
        print(cell.cell_contents)
    except NameError as error:
        print(error)


def compiled():
    def read():
        return late

    try:
        exec(inner, {}, closure=read.__closure__)
    except NameError as error:
        print(error)
    try:
        print(read())
    except NameError as error:
        print(error)
    late = 2
    exec(inner, {}, closure=read.__closure__)
    print(read(), late)


compiled()


# A source gives its class other bases, compiled ones.
class Quiet:
    def __init__(self, name):
        self.name = name
        self.volume = 1

    def describe(self):
        return f"{self.name} says nothing at {self.volume}"


class Loud:
    def __init__(self, name):
        self.volume = 9
        self.name = name

    def describe(self):
        self.volume += 1
        return f"{self.shout()} at {self.volume}"

    def shout(self):
        return self.name.upper() + "!"


exec("""
class Read(Quiet):
    def describe(self):
        return "read " + super().describe()
class Low(Read):
    def shout(self):
        return self.name
read, low = Read("text"), Low("low")
print(read.describe(), low.describe(), sep=", ")
Read.__bases__ = (Loud,)
print(read.describe(), low.describe(), Low("new").describe(), sep=", ")
try:
    Read.__bases__ = (int,)
except TypeError as error:
    print(error)
print(Low.__mro__)
""", {"Quiet": Quiet, "Loud": Loud, "__name__": "source"})
