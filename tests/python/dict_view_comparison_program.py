import ast
from collections import OrderedDict, defaultdict


class Quiet(dict):
    pass


class Loud(dict):
    def keys(self):
        return ["loud"]


class Mapping:
    def keys(self):
        return {"a", "b"}

    def items(self):
        return [("a", 1)]


EXPECTED = {"descr", "order", "shape"}


def check(header):
    d = ast.literal_eval(header)
    if EXPECTED != d.keys():
        return "bad " + repr(sorted(d.keys()))
    return "good"


print(check("{'shape': (4,), 'descr': '<f8', 'order': False}"), check("{'shape': 1}"))
d = {"a": 1, "b": 2}
e = {"b": 2, "a": 1}
print(d.keys() == e.keys(), d.keys() != e.keys(), d.items() == e.items(), d.items() != {"a": 1}.items())
print(d.keys() == {"a", "b"}, {"a"} < d.keys(), d.keys() <= {"a"}, d.keys() >= frozenset("a"), d.keys() > e.keys())
print(d.keys() == ["a", "b"], ["a", "b"] == d.keys(), d.keys() == 3, d.keys() != None)
print({"x": [1]}.items() == {"x": [1]}.items(), {"x": [1]}.items() == {"x": [2]}.items())
print(OrderedDict(e).keys() == d.keys(), defaultdict(int, d).keys() == {"a", "b"}, Quiet(d).keys() == {"b", "a"})
print(Loud(d).keys() == ["loud"], Loud(d).keys() == {"a", "b"})


def dynamic(left, right):
    return left.keys() == right.keys(), left.items() == right.items(), left.keys() == {"a", "b"}


print(dynamic(d, e), dynamic(Mapping(), d), dynamic(d, Quiet(e)))
if d.keys() == e.keys() and not d.keys() != {"b", "a"}:
    print("same keys")
try:
    d.keys() < 3
except TypeError as error:
    print("TypeError")
try:
    dynamic(3, d)
except AttributeError as error:
    print(error)
