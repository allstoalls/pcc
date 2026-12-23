"""Which user classes a sequence or a mapping pattern takes."""

from abc import ABCMeta
from collections import abc


class Squares(abc.Sequence):
    def __init__(self, count):
        self.count = count

    def __len__(self):
        return self.count

    def __getitem__(self, index):
        if index < 0:
            index += self.count
        if not 0 <= index < self.count:
            raise IndexError(index)
        return index * index


class Letters(abc.Mapping):
    def __init__(self, text):
        self.text = text

    def __len__(self):
        return len(self.text)

    def __iter__(self):
        return iter(self.text)

    def __getitem__(self, key):
        found = self.text.find(key)
        if found < 0:
            raise KeyError(key)
        return found


class Both(abc.Sequence, abc.Mapping):
    def __len__(self):
        return 0

    def __getitem__(self, index):
        raise IndexError(index)

    def __iter__(self):
        return iter(())


class LikeSequence:
    """Has the methods of a sequence and is none."""

    def __len__(self):
        return 2

    def __getitem__(self, index):
        if index < 2:
            return index
        raise IndexError(index)


class Registered(LikeSequence):
    pass


class BelowRegistered(Registered):
    pass


class Early:
    def __len__(self):
        return 1

    def get(self, key, default=None):
        return "got" if key == "a" else default

    def keys(self):
        return ["a"]

    def __getitem__(self, key):
        return "item"


class BelowEarly(Early):
    pass


class Flagged(metaclass=ABCMeta):
    __abc_tpflags__ = 1 << 5

    def __len__(self):
        return 1

    def __getitem__(self, index):
        if index < 1:
            return "flagged"
        raise IndexError(index)


class Collected(abc.Collection):
    def __len__(self):
        return 0

    def __iter__(self):
        return iter(())

    def __contains__(self, item):
        return False


def kind(value):
    match value:
        case [first, *rest]:
            return ("sequence", first, rest)
        case []:
            return "empty sequence"
        case {"a": a, **rest}:
            return ("mapping", a, rest)
        case {}:
            return "mapping without a"
    return None


print(kind(Early()), kind(BelowEarly()))
abc.Sequence.register(Registered)
abc.MutableMapping.register(Early)
for value in (Squares(4), Squares(0), Letters("cab"), Letters("xy"), Both(), LikeSequence(), Registered(),
              BelowRegistered(), Early(), BelowEarly(), Flagged(), Collected(), {}.keys(), {"a": 1}.items()):
    print(type(value).__name__, kind(value))


@abc.MutableSequence.register
class Decorated(LikeSequence):
    pass


print(kind(Decorated()))
print("__abc_tpflags__" in vars(abc.Sequence), "__abc_tpflags__" in vars(Flagged), hasattr(Flagged, "__abc_tpflags__"))
match Squares(6):
    case [0, one, *middle, last]:
        print(one, middle, last)
match Letters("ab"):
    case {"a": first, "z": _}:
        print("no")
    case {"b": second, **others}:
        print(second, others)
match Squares(2):
    case abc.Mapping():
        print("no")
    case abc.Sequence() as found:
        print("a sequence of", len(found))
