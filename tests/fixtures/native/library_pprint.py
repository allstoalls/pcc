# pprint over nested containers, dataclasses, recursion and its options.
import collections, dataclasses, pprint, types, io

data = {"name": "a long enough value to be wrapped " * 3, "numbers": list(range(40)), "nested": {"b": (1, 2, {"c": {3, 1, 2}}), "a": [b"bytes" * 20, None]}}
pprint.pprint(data)
pprint.pprint(data, width=40, indent=2, compact=True, sort_dicts=False)
pprint.pp({"z": 1, "a": [1, 2]}, depth=1)
print(pprint.pformat(10 ** 9, underscore_numbers=True), pprint.isreadable(data), pprint.isrecursive(data))
loop = [1]; loop.append(loop)
print(pprint.pformat(loop).split(" ")[0:3], pprint.isrecursive(loop), pprint.isreadable(loop))
print(pprint.saferepr({"b": 1, "a": "x\n'"}))


@dataclasses.dataclass
class Point:
    first: int
    second: str = "text " * 10
    third: list = dataclasses.field(default_factory=lambda: list(range(20)))


pprint.pprint(Point(1)); pprint.pprint([Point(2)], width=30)
for value in (collections.OrderedDict(b=1, a=2), collections.Counter("abracadabra" * 3), collections.defaultdict(list, {i: [i] * 10 for i in range(8)}),
              collections.deque(range(30), maxlen=30), collections.ChainMap({i: "value" for i in range(9)}, {"x": 1}), types.SimpleNamespace(first="a" * 40, second="b" * 40),
              types.MappingProxyType({i: "value" for i in range(9)}), collections.UserDict({i: "value" for i in range(9)}), collections.UserList(range(30)),
              collections.UserString("words " * 20), frozenset(range(30)), bytearray(b"x" * 100), {(1, "a"): 1, 2: 3, "k": 4}):
    pprint.pprint(value, width=60)


class Own(pprint.PrettyPrinter):
    def format(self, value, context, maxlevels, level):
        if isinstance(value, float):
            return "%.2f" % value, True, False
        return super().format(value, context, maxlevels, level)


stream = io.StringIO()
Own(stream=stream, width=20).pprint([1.23456, {"a": 2.5}, "text"]); print(stream.getvalue())
for options in ({"indent": -1}, {"depth": 0}, {"width": 0}):
    try:
        pprint.PrettyPrinter(**options)
    except ValueError as error:
        print(error)
