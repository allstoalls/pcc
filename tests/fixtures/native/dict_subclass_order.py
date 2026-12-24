"""dict has its own place among the bases of a dict subclass."""

from collections import Counter, OrderedDict, defaultdict
from collections.abc import Hashable, Mapping, MutableMapping, Reversible


class Plain(dict):
    pass


class Child(Plain):
    pass


class Mixin:
    kind = "mixin"

    def get(self, key, default=None):
        return "mixin " + str(key)

    def extra(self):
        return "extra"

    def __len__(self):
        return 99

    def __repr__(self):
        return "Mixin()"


class DictFirst(dict, Mixin):
    pass


class MixinFirst(Mixin, dict):
    pass


class Later(Plain, Mixin):
    pass


for cls in (Plain, Child, DictFirst, MixinFirst, Later):
    print(cls.__name__, cls.__mro__, cls.__bases__, cls.__base__)
    print(issubclass(cls, dict), dict in cls.mro(), cls in dict.__subclasses__())

made = type("Made", (dict,), {"kind": "made"})
print(made.__mro__, made.__bases__, made(a=1))

# The class named first among the bases answers.
for cls in (DictFirst, MixinFirst, Later):
    value = cls(a=1, b=2)
    print(cls.__name__, value.get("a"), len(value), value, value.extra(), value.kind)
    print(cls.get(value, "b"), cls.__len__(value), dict.get(value, "b"), dict.__len__(value))
    print(getattr(value, "get")("a"), sorted(value.items()), "a" in value, value["a"])


class Loud(dict):
    def __getitem__(self, key):
        return "loud " + str(super().__getitem__(key))

    def __missing__(self, key):
        return "missing " + str(key)

    def __setitem__(self, key, value):
        super().__setitem__(key, value * 2)


loud = Loud(x=1)
loud["y"] = 2
print(loud, loud.get("y"), loud["y"])


class Cooperative(Mixin, dict):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.made = True

    def get(self, key, default=None):
        return "own+" + super().get(key, default)


value = Cooperative({"k": 5}, j=6)
print(value.get("k"), value.made, dict(value), value == {"k": 5, "j": 6})


class WithSlots(dict):
    __slots__ = ("note",)


slotted = WithSlots(a=1)
slotted.note = "kept"
print(slotted, slotted.note, WithSlots.__mro__, WithSlots.__base__)

for cls in (Counter, OrderedDict, defaultdict):
    print(cls.__name__, dict in cls.__mro__, issubclass(cls, dict), issubclass(cls, Mapping))
for cls in (Plain, Child, Counter, OrderedDict, defaultdict):
    print(cls.__name__, [issubclass(cls, abc) for abc in (Hashable, Mapping, MutableMapping, Reversible)])


def fetch(mapping):
    """Read, count, walk and copy a mapping of any class."""
    pairs = [(key, item) for key, item in mapping.items()]
    merged = {**mapping}
    return mapping.get("a"), len(mapping), pairs, merged, list(mapping), bool(mapping)


for item in ({"a": 1}, Plain(a=1), Child(a=1), DictFirst(a=1), OrderedDict(a=1), Counter(a=1)):
    print(type(item).__name__, fetch(item))
    match item:
        case {"a": found, **rest}:
            print("matched", found, rest)

for call in (lambda: Plain(1), lambda: Plain([1]), lambda: Plain({}, {}), lambda: Plain().missing,
             lambda: Plain()["nothing"], lambda: {Plain(): 1}):
    try:
        print(call())
    except Exception as error:
        print(type(error).__name__, error)

print(list(reversed(Plain(a=1, b=2))), list(reversed(Child(a=1, c=3))))
for item in (OrderedDict([("a", 1), ("c", 3)]), Counter("aab"), DictFirst(a=1, b=2)):
    print(type(item).__name__, list(reversed(item)), list(reversed(item.items())), list(item.__reversed__()))
