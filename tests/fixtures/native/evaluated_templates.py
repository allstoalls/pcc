"""Template strings in source that a running program compiles."""
import ast
import string.templatelib  # what the source imports must be in the program

SOURCE = '''
from string.templatelib import Interpolation, Template

name = "World"
width = 5
t = t"Hello {name!r:>{width}} and {width=} {name.upper()!s}{ width + 1 :03d}" t" end"
print(repr(t))
print(t.strings, t.values, type(t) is Template, type(t).__module__)
for one in t.interpolations:
    print(one, type(one) is Interpolation)
print(list(t), t"", t"plain", t"{1}{2}", rt"\\x41{1}\\n")
print(t"outer {t'inner {name}'} {f'{name}'}".values)
print((t"a{1}" + t"b{2}c").strings)

def make(value, *rest):
    return t"{value}{rest!s:<{len(rest)}}{[part for part in rest]}{(lambda: value)()}"

made = make(1, "x", "y")
print(made.strings, made.values, [one.expression for one in made.interpolations])

def parts():
    template = t"{yield 1} and {(yield 2)!r}"
    yield template.values

steps = parts()
print(next(steps), steps.send("first"), steps.send("second"))

class Holder:
    text = t"{name}"
    def show(self, *, one=t"{width}"):
        return one.values, self.text.values

print(Holder().show())
match t"value {width}":
    case Template(strings=(first, last), interpolations=(Interpolation(value, text),)):
        print(first, last, value, text)
try:
    t"{missing}"
except NameError as error:
    print(error)
'''

print(string.templatelib.Template("a"))
exec(SOURCE, {})
exec(compile(ast.parse(SOURCE), "tree", "exec"), {})
print(eval("t'{a!a:>4}'", {"a": "\xe9"}))

one = ast.Constant(1)
cases = (
    ast.TemplateStr([]), ast.TemplateStr([ast.Constant("a"), ast.Constant("b")]),
    ast.TemplateStr([ast.Interpolation(one, "x", -1), ast.Interpolation(ast.Constant(2), "y", 97)]),
    ast.TemplateStr([one]), ast.Interpolation(one, "x", -1, ast.JoinedStr([ast.Constant("abc")])),
    ast.Interpolation(one, 5, -1), ast.Interpolation(one, "x", 5), ast.Interpolation(one, None, 114, one),
    ast.JoinedStr([ast.Interpolation(one, "x", -1)]),
)
for case in cases:
    try:
        print(repr(eval(compile(ast.fix_missing_locations(ast.Expression(case)), "tree", "eval"))))
    except SystemError as error:
        print(type(error).__name__, error)
for source in ("t'{a", "t'{}'", "t'{a!x}'", "t'a' 'b'", "t'}'"):
    try:
        compile(source, "f", "eval")
    except SyntaxError as error:
        print(error.msg, error.offset)
