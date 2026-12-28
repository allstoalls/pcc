# Template strings (PEP 750) and the objects they make.
from string.templatelib import Interpolation, Template, convert

name = "World"
width = 5
t = t"Hello {name!r:>{width}} and {width=} {name.upper()!s}{ width + 1 :03d}" t" end"
print(repr(t))
print(t.strings, t.values, type(t).__name__, type(t).__module__)
for one in t.interpolations:
    print(one, one.value, one.expression, one.conversion, one.format_spec)
print(list(t), [type(part) is Interpolation for part in t])
print(t"", list(t""), t"plain", t"{1}{2}", t"\x41{1}\n", rt"\x41{1}\n", t'''a
{
 name
}''')


def html(template):
    out = []
    for part in template:
        if isinstance(part, str):
            out.append(part)
        else:
            out.append(format(convert(part.value, part.conversion), part.format_spec).replace("<", "&lt;"))
    return "".join(out)


bad = "<script>"
print(html(t"<p>{bad}</p>{3.14159:.2f}{bad!r}"))
nested = t"outer {t'inner {name}'}"
print(nested.interpolations[0].value.values, f"{t'x{1}'.strings}")
print((t"a{1}" + t"b{2}c").strings, Template("a", "b", Interpolation(1, "x"), Interpolation(2)).strings)
match t"value {width}":
    case Template(strings=(first, last), interpolations=(Interpolation(value, text),)):
        print(first, last, value, text)


def attempt(function):
    try:
        return function()
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


for case in (
    lambda: t + "x", lambda: Template(1), lambda: Interpolation(1, "x", "q"), lambda: Interpolation(1, 2),
    lambda: Interpolation(1), lambda: t == t, lambda: t"a" == t"a", lambda: hash(t) == hash(t),
    lambda: Template(x=1), lambda: Interpolation.__match_args__, lambda: setattr(t, "strings", 1),
    lambda: setattr(t.interpolations[0], "value", 1), lambda: Interpolation(1, "x", None, 5),
    lambda: Template[int], lambda: type("T", (Template,), {}), lambda: convert(1, "x"), lambda: convert("é", "a"),
    lambda: t"{undefined}", lambda: t.__reduce__()[1] == (t.strings, t.interpolations),
    lambda: Interpolation(4, "four").__reduce__()[1], lambda: hasattr(t, "__dict__"),
    lambda: [part for part in (lambda x: t"{x} {name}")(7)],
):
    print(attempt(case))


def by_package():
    import string.templatelib
    return string.templatelib.Template is Template, string.digits


print(by_package())


def capture(token):
    return t"{token!r:>6}"


held = []
first = capture(held)
second = capture(held)
a = first.interpolations[0]
b = second.interpolations[0]
print(first is second, a is b, a.value is held, b.value is held)
held.append(42)
print(first.values, second.values, a.expression, a.conversion, a.format_spec)
print(attempt(lambda: delattr(first, "strings")), attempt(lambda: setattr(a, "expression", "other")))
