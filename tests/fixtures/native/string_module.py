# The string module: templates, Formatter and its parsers.
import string
import _string

print(string.ascii_letters, string.digits, string.punctuation, repr(string.whitespace), len(string.printable))
print(string.capwords("hello   big wORLD"), string.capwords("a-b-c", "-"))
form = string.Template("$who likes ${what} for $$5 $Who")
print(form.substitute(who="tim", what="kung pao", Who=1), form.safe_substitute(who="tim"), form.get_identifiers(),
      form.is_valid(), string.Template("$ x").is_valid())


def attempt(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


print(attempt(form.substitute, who=1), attempt(string.Template("a $ b\n$1").substitute), sep="\n")


class Percent(string.Template):
    delimiter = "%"
    idpattern = "[a-z]+_[a-z]+"


print(Percent("%a_b %a $c").safe_substitute({"a_b": 1}), Percent.pattern.pattern == Percent.pattern.pattern)


class Named(string.Formatter):
    def get_value(self, key, args, kwargs):
        return kwargs.get(key, "<" + str(key) + ">") if isinstance(key, str) else super().get_value(key, args, kwargs)

    def convert_field(self, value, conversion):
        return value.upper() if conversion == "u" else super().convert_field(value, conversion)


print(Named().format("{0} {a!u} {b:>{w}} {c[1]} {d.real:.1f} {{}}", 1, a="x", b=2, w=5, c=[1, 2], d=3))
formatter = string.Formatter()
print(formatter.format("{} {} {x!r}", 1, "b", x="q"), formatter.vformat("{0[k]}", ({"k": 5},), {}))
for text in ("{", "}", "{0", "{!", "{a!r", "{a!rx}", "{a:{b}", "{a{b}", "{0} {}", "{} {0}", "{a.}", "{a[0]x}", "{a[}",
             "{" + "9" * 25 + "}", "{x}", "{3}"):
    print(repr(text), attempt(formatter.format, text, 1, a="q"))
print(list(_string.formatter_parser("a{b.c[0]!r:>{w}}{{x}}")), _string.formatter_field_name_split("a.b[0][x].c")[0],
      list(_string.formatter_field_name_split("a.b[0][x].c")[1]), attempt(_string.formatter_parser, 5))
print(attempt(formatter.format), attempt(string.Formatter.format), string.Template.__doc__)
