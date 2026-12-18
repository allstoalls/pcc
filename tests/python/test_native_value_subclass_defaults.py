"""An instance of a subclass of int, float, str or tuple always has a value.

The builtin's ``__new__`` supplies it, 0, 0.0, '' or (), when the class is
called without arguments (Library Reference, "Built-in Functions": ``int()``,
``float()``, ``str()`` and ``tuple()``). The second test is about names: a
parameter hides the function of the same name (Language Reference 4.2.1).
Each program prints the same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

from tests.python.test_native_lambda_arguments import _native_output

_DEFAULTS = '''\
class Int(int): pass
class Float(float): pass
class Text(str): pass
class Row(tuple): pass
class Deep(Int): pass
class Marked(int):
    def __init__(self):
        self.mark = "m"

number = Int()
print(number == 0, number, number + 2, hash(number), {number: 1}[0], bool(number))
print({(Int(), 1): "key"}[0, 1], Deep() - 1, Float() + 1, Float() == 0)
print(len(Text()), Text() + "a", Text() == "", hash(Text()) == hash(""), {Text(): 1}[""])
print(len(Row()), Row() + (1,), hash(Row()) == hash(()), {Row(): 1}[()])
marked = Marked()
print(marked.mark, marked + 1, type(marked).__name__)
print([type(cls()).__name__ for cls in (Int, Float, Text, Row, Deep)])
'''

_SHADOWED = '''\
def template(pattern, template):
    return template[1:]

def only(only, /):
    return only.upper()

def star(*star):
    return len(star), star[0]

def named(**named):
    return named["a"]

def size(x) -> int:
    return 3

class Box:
    def size(self) -> str:
        return "s" + str(size(self))
    def label(self, label):
        return label + "!"

def outer():
    def inner(inner=(1, 2)):
        return inner[0]
    return inner()

def factorial(n):
    return 1 if n == 0 else n * factorial(n - 1)

print(template(1, [1, 2, 3]), only("ab"), star(1, 2), named(a=3))
print(Box().size(), Box().label("x"), outer(), factorial(5))
'''


def test_subclasses_of_value_types_have_a_default_value(tmp_path):
    expected, native = _native_output(tmp_path, "value_defaults", _DEFAULTS)
    assert native == expected


def test_parameter_hides_the_function_of_its_name(tmp_path):
    expected, native = _native_output(tmp_path, "shadowed_names", _SHADOWED)
    assert native == expected
