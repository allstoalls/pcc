"""Methods that a class inherits from a builtin type, called in every way.

Each call is written out, as a program has it: on the instance, with super(),
and through the type. Every line must equal CPython's.
"""
import collections


def shown(value):
    if isinstance(value, (set, frozenset)):
        return "%s%s" % (type(value).__name__, sorted(value, key=repr))
    if type(value).__name__ in ("dict_keys", "dict_values", "dict_items", "generator") or "iterator" in type(value).__name__:
        return "%s%s" % (type(value).__name__, list(value))
    return "%s %r" % (type(value).__name__, value)


def failure(value, error):
    """CPython names the receiver's class where super() or a method kept in a name gets a wrong number of arguments."""
    text = str(error)
    if isinstance(value, KINDS) and " given)" in text:
        text = text.replace(type(value).__name__ + ".", type(value).__base__.__name__ + ".")
    return "%s: %s" % (type(error).__name__, text)


def run(title, make, calls):
    for number, call in enumerate(calls):
        value = make()
        try:
            result = shown(call(value))
        except Exception as error:
            result = failure(value, error)
        print(title, number, "|", result, "|", shown(value))


class Items(list):
    def s_append(self, item):
        return super().append(item)

    def s_extend(self, more):
        return super().extend(more)

    def s_insert(self, at, item):
        return super().insert(at, item)

    def s_pop(self):
        return super().pop()

    def s_pop_at(self, at):
        return super().pop(at)

    def s_remove(self, item):
        return super().remove(item)

    def s_index(self, item):
        return super().index(item)

    def s_count(self, item):
        return super().count(item)

    def s_sort(self):
        return super().sort()

    def s_sort_by(self, key):
        return super().sort(key=key, reverse=True)

    def s_get(self, at):
        return super().__getitem__(at)

    def s_set(self, at, item):
        return super().__setitem__(at, item)

    def s_del(self, at):
        return super().__delitem__(at)

    def s_len(self):
        return super().__len__()

    def s_iter(self):
        return super().__iter__()

    def s_has(self, item):
        return super().__contains__(item)

    def s_wrong(self):
        return super().append()

    def s_wrong_two(self):
        return super().append(1, 2)


class Table(dict):
    def s_get(self, key):
        return super().get(key)

    def s_get_or(self, key, other):
        return super().get(key, other)

    def s_setdefault(self, key, value):
        return super().setdefault(key, value)

    def s_pop(self, key):
        return super().pop(key)

    def s_pop_or(self, key, other):
        return super().pop(key, other)

    def s_popitem(self):
        return super().popitem()

    def s_update(self, more):
        return super().update(more)

    def s_update_names(self):
        return super().update(x=1, y=2)

    def s_keys(self):
        return super().keys()

    def s_values(self):
        return super().values()

    def s_items(self):
        return super().items()

    def s_copy(self):
        return super().copy()

    def s_clear(self):
        return super().clear()

    def s_getitem(self, key):
        return super().__getitem__(key)

    def s_setitem(self, key, value):
        return super().__setitem__(key, value)

    def s_delitem(self, key):
        return super().__delitem__(key)

    def s_has(self, key):
        return super().__contains__(key)

    def s_len(self):
        return super().__len__()

    def s_iter(self):
        return super().__iter__()

    def s_wrong(self):
        return super().get()

    def s_wrong_three(self):
        return super().get(1, 2, 3)


class Names(set):
    def s_add(self, item):
        return super().add(item)

    def s_discard(self, item):
        return super().discard(item)

    def s_remove(self, item):
        return super().remove(item)

    def s_pop(self):
        return super().pop()

    def s_update(self, more):
        return super().update(more)

    def s_union(self, more):
        return super().union(more)

    def s_union_two(self, one, two):
        return super().union(one, two)

    def s_copy(self):
        return super().copy()

    def s_has(self, item):
        return super().__contains__(item)


class Fixed(frozenset):
    def s_union(self, more):
        return super().union(more)

    def s_has(self, item):
        return super().__contains__(item)


class Pair(tuple):
    def s_count(self, item):
        return super().count(item)

    def s_index(self, item):
        return super().index(item)

    def s_get(self, at):
        return super().__getitem__(at)

    def s_len(self):
        return super().__len__()

    def s_iter(self):
        return super().__iter__()

    def s_wrong(self):
        return super().count()


class Text(str):
    def s_startswith(self, prefix):
        return super().startswith(prefix)

    def s_find(self, part):
        return super().find(part)

    def s_split(self, by):
        return super().split(by)

    def s_upper(self):
        return super().upper()

    def s_len(self):
        return super().__len__()

    def s_wrong(self):
        return super().upper(1)

    def s_wrong_none(self):
        return super().startswith()


class Data(bytes):
    def s_decode(self):
        return super().decode()

    def s_find(self, part):
        return super().find(part)

    def s_wrong(self):
        return super().hex(1, 2, 3)


class Bytes(bytearray):
    def s_append(self, item):
        return super().append(item)

    def s_pop(self):
        return super().pop()


class Number(int):
    def s_bits(self):
        return super().bit_length()

    def s_add(self, other):
        return super().__add__(other)

    def s_wrong(self):
        return super().bit_length(1)


class Real(float):
    def s_whole(self):
        return super().is_integer()

    def s_wrong(self):
        return super().is_integer(1)


KINDS = (Items, Table, Names, Fixed, Pair, Text, Data, Bytes, Number, Real)


def lists():
    run("list", lambda: Items([3, 1, 2, 1]), [
        lambda s: s.append(4), lambda s: s.append(), lambda s: s.append(1, 2), lambda s: s.extend([5, 6]),
        lambda s: s.extend(s), lambda s: s.extend((7,)), lambda s: s.extend("ab"), lambda s: s.extend(5),
        lambda s: s.extend(Items([8])), lambda s: s.insert(0, 9), lambda s: s.insert(-1, 9), lambda s: s.insert(99, 9),
        lambda s: s.insert(True, 9), lambda s: s.insert("a", 9), lambda s: s.insert(1), lambda s: s.pop(), lambda s: s.pop(0),
        lambda s: s.pop(-2), lambda s: s.pop(9), lambda s: s.pop("a"), lambda s: s.pop(1, 2), lambda s: s.remove(1),
        lambda s: s.remove(7), lambda s: s.remove(), lambda s: s.index(1), lambda s: s.index(1, 2), lambda s: s.index(1, 0, 1),
        lambda s: s.index(7), lambda s: s.count(1), lambda s: s.count(7), lambda s: s.reverse(), lambda s: s.reverse(1),
        lambda s: s.sort(), lambda s: s.sort(reverse=True), lambda s: s.sort(key=lambda n: -n), lambda s: s.sort(1),
        lambda s: s.copy(), lambda s: s.clear(), lambda s: s.clear(1), lambda s: s.__len__(), lambda s: s.__iter__(),
        lambda s: s.__getitem__(1), lambda s: s.__getitem__(slice(1, 3)), lambda s: s.__getitem__(9), lambda s: s.__getitem__("a"),
        lambda s: s.__setitem__(0, 8), lambda s: s.__setitem__(slice(0, 2), [7, 7, 7]), lambda s: s.__setitem__(9, 1),
        lambda s: s.__delitem__(0), lambda s: s.__delitem__(9), lambda s: s.__contains__(3), lambda s: s.__contains__(7),
        lambda s: s.missing(),
    ])
    run("list empty", Items, [
        lambda s: s.pop(), lambda s: s.append(1), lambda s: s.extend([1]), lambda s: s.index(1), lambda s: s.sort(),
        lambda s: s.copy(), lambda s: s.__len__(), lambda s: s.count(1), lambda s: s.insert(0, 1), lambda s: s.remove(1),
    ])
    run("list super", lambda: Items([3, 1, 2]), [
        lambda s: s.s_append(4), lambda s: s.s_extend([5]), lambda s: s.s_extend(s), lambda s: s.s_insert(0, 9), lambda s: s.s_pop(),
        lambda s: s.s_pop_at(0), lambda s: s.s_pop_at(9), lambda s: s.s_remove(1), lambda s: s.s_remove(7), lambda s: s.s_index(2),
        lambda s: s.s_count(1), lambda s: s.s_sort(), lambda s: s.s_sort_by(lambda n: n), lambda s: s.s_get(1), lambda s: s.s_get(9),
        lambda s: s.s_set(0, 5), lambda s: s.s_del(0), lambda s: s.s_len(), lambda s: s.s_iter(), lambda s: s.s_has(3),
        lambda s: s.s_wrong(), lambda s: s.s_wrong_two(),
    ])
    run("list type", lambda: Items([3, 1, 2]), [
        lambda s: list.append(s, 4), lambda s: list.append(s), lambda s: list.append(), lambda s: list.append(5, 4),
        lambda s: list.append((), 4), lambda s: list.extend(s, [5]), lambda s: list.extend(s), lambda s: list.extend(),
        lambda s: list.extend(5, []), lambda s: list.insert(s, 0, 9), lambda s: list.insert(s, 0), lambda s: list.pop(s),
        lambda s: list.pop(s, 0), lambda s: list.pop(s, 0, 1), lambda s: list.pop({}), lambda s: list.remove(s, 1),
        lambda s: list.remove(s, 7), lambda s: list.index(s, 2), lambda s: list.index(s, 2, 1, 3), lambda s: list.index(s),
        lambda s: list.index(s, 7), lambda s: list.count(s, 1), lambda s: list.count(s), lambda s: list.reverse(s),
        lambda s: list.reverse(s, 1), lambda s: list.copy(s), lambda s: list.copy(), lambda s: list.copy(7), lambda s: list.clear(s),
        lambda s: list.sort(s), lambda s: list.sort(s, reverse=True), lambda s: list.sort(7), lambda s: list.__getitem__(s, 1),
        lambda s: list.__setitem__(s, 1, 8), lambda s: list.__delitem__(s, 1), lambda s: list.__len__(s), lambda s: list.__contains__(s, 2),
        lambda s: list.__iter__(s), lambda s: list.append([1], 2), lambda s: list.count([1, 1], 1), lambda s: list.index([4, 5], 5),
        lambda s: list.append(x=1), lambda s: list.append(s, x=1), lambda s: s.append(x=1), lambda s: s.pop(x=1),
    ])
    print(list.extend is list.extend, list.append is list.append, Items.append is list.append, set.add is set.add, dict.get is dict.get)
    print(list.extend, set.union, frozenset.union, dict.get, list.extend.__name__, set.union.__qualname__, type(set.add).__name__)


def dicts():
    run("dict", lambda: Table({1: "a", 2: "b"}), [
        lambda s: s.get(1), lambda s: s.get(9), lambda s: s.get(9, "z"), lambda s: s.get(1, "z"), lambda s: s.get(), lambda s: s.get(1, 2, 3),
        lambda s: s.get([]), lambda s: s.get(1.0), lambda s: s.get(True), lambda s: s.setdefault(1), lambda s: s.setdefault(9),
        lambda s: s.setdefault(9, "z"), lambda s: s.setdefault([]), lambda s: s.setdefault(), lambda s: s.pop(1), lambda s: s.pop(9),
        lambda s: s.pop(9, "z"), lambda s: s.pop(1, "z"), lambda s: s.pop(), lambda s: s.pop([]), lambda s: s.popitem(), lambda s: s.popitem(1),
        lambda s: s.keys(), lambda s: s.values(), lambda s: s.items(), lambda s: s.keys(1), lambda s: s.update({3: "c"}), lambda s: s.update(s),
        lambda s: s.update(Table({4: "d"})), lambda s: s.update([(5, "e")]), lambda s: s.update(x=1), lambda s: s.update({3: 1}, x=1),
        lambda s: s.update(5), lambda s: s.update(), lambda s: s.update(1, 2), lambda s: s.copy(), lambda s: type(s.copy()).__name__,
        lambda s: s.clear(), lambda s: s.clear(1), lambda s: s.__getitem__(1), lambda s: s.__getitem__(9), lambda s: s.__setitem__(1, "q"),
        lambda s: s.__setitem__([], 1), lambda s: s.__delitem__(1), lambda s: s.__delitem__(9), lambda s: s.__contains__(1),
        lambda s: s.__contains__([]), lambda s: s.__len__(), lambda s: s.__iter__(), lambda s: s.fromkeys([1, 2], 3), lambda s: Table.fromkeys("ab"),
        lambda s: s.missing(), lambda s: s.get(key=1), lambda s: s.keys() is s.keys(), lambda s: list(s.items().mapping.items()),
    ])
    run("dict empty", Table, [
        lambda s: s.popitem(), lambda s: s.get(1), lambda s: s.setdefault(1, 2), lambda s: s.pop(1), lambda s: s.pop(1, 2), lambda s: s.update({1: 2}),
        lambda s: s.items(), lambda s: s.copy(), lambda s: s.__len__(), lambda s: s.__setitem__(1, 2), lambda s: s.clear(),
    ])
    run("dict super", lambda: Table({1: "a", 2: "b"}), [
        lambda s: s.s_get(1), lambda s: s.s_get(9), lambda s: s.s_get_or(9, "z"), lambda s: s.s_setdefault(9, "z"), lambda s: s.s_pop(1),
        lambda s: s.s_pop(9), lambda s: s.s_pop_or(9, "z"), lambda s: s.s_popitem(), lambda s: s.s_update({3: 4}), lambda s: s.s_update([(3, 4)]),
        lambda s: s.s_update_names(), lambda s: s.s_keys(), lambda s: s.s_values(), lambda s: s.s_items(), lambda s: s.s_copy(), lambda s: s.s_clear(),
        lambda s: s.s_getitem(1), lambda s: s.s_getitem(9), lambda s: s.s_setitem(1, 5), lambda s: s.s_delitem(1), lambda s: s.s_delitem(9),
        lambda s: s.s_has(1), lambda s: s.s_len(), lambda s: s.s_iter(), lambda s: s.s_wrong(), lambda s: s.s_wrong_three(),
    ])
    run("dict type", lambda: Table({1: "a"}), [
        lambda s: dict.get(s, 1), lambda s: dict.get(s, 9, 8), lambda s: dict.get(s), lambda s: dict.get(), lambda s: dict.get([], 1),
        lambda s: dict.setdefault(s, 5, 6), lambda s: dict.pop(s, 1), lambda s: dict.pop(s, 9), lambda s: dict.items(s), lambda s: dict.update(s, {7: 8}),
        lambda s: dict.update(s, x=8), lambda s: dict.__getitem__(s, 1), lambda s: dict.__getitem__(s, 9), lambda s: dict.__setitem__(s, 1, 2),
        lambda s: dict.__delitem__(s, 1), lambda s: dict.__contains__(s, 1), lambda s: dict.__len__(s), lambda s: dict.copy(s),
        lambda s: dict.get({1: 2}, 1), lambda s: dict.items({1: 2}), lambda s: dict.__getitem__({1: 2}, 3), lambda s: dict.items(1),
    ])


def sets():
    run("set", lambda: Names([1, 2, 3]), [
        lambda s: s.add(4), lambda s: s.add(1), lambda s: s.add([]), lambda s: s.add(), lambda s: s.discard(1), lambda s: s.discard(9),
        lambda s: s.discard({1}), lambda s: s.remove(1), lambda s: s.remove(9), lambda s: s.remove([]), lambda s: s.remove({7}),
        lambda s: len(s.copy()), lambda s: type(s.copy()).__name__, lambda s: s.clear(), lambda s: s.update([7, 8]), lambda s: s.update(s),
        lambda s: s.update({7}), lambda s: s.update([7], [8]), lambda s: s.update(), lambda s: s.update(5), lambda s: s.union([9]),
        lambda s: s.union(), lambda s: s.union([9], [10]), lambda s: s.union(Names([5])), lambda s: s.intersection([1, 9]),
        lambda s: s.intersection({1}), lambda s: s.difference([1]), lambda s: s.symmetric_difference([1, 9]), lambda s: s.intersection_update([1]),
        lambda s: s.difference_update([1]), lambda s: s.symmetric_difference_update([1, 9]), lambda s: s.issubset([1, 2, 3, 4]),
        lambda s: s.issuperset([1]), lambda s: s.isdisjoint([9]), lambda s: s.isdisjoint([1]), lambda s: s.issubset(5), lambda s: s.__contains__(1),
        lambda s: s.__contains__({1}), lambda s: s.__contains__([]), lambda s: s.__len__(), lambda s: sorted(s.__iter__()), lambda s: s.union(5),
        lambda s: s.symmetric_difference([1], [2]),
    ])
    run("set empty", Names, [lambda s: s.pop(), lambda s: s.add(1), lambda s: s.union([1]), lambda s: s.update([1]), lambda s: s.copy(), lambda s: s.__len__()])
    run("set one", lambda: Names([5]), [lambda s: s.pop(), lambda s: s.pop(1), lambda s: s.s_pop()])
    run("set super", lambda: Names([1, 2]), [
        lambda s: s.s_add(3), lambda s: s.s_discard(1), lambda s: s.s_remove(1), lambda s: s.s_remove(9), lambda s: s.s_update([5]),
        lambda s: s.s_union([5]), lambda s: s.s_union_two([5], [6]), lambda s: s.s_copy(), lambda s: s.s_has(1),
    ])
    run("set type", lambda: Names([1, 2]), [
        lambda s: set.add(s, 3), lambda s: set.add(s), lambda s: set.add(), lambda s: set.add([], 1), lambda s: set.add(frozenset(), 1),
        lambda s: set.union(s, [3]), lambda s: set.union(frozenset([1]), [3]), lambda s: set.union({1}, [3], [4]), lambda s: set.union(),
        lambda s: set.discard(s, 1), lambda s: set.remove(s, 9), lambda s: set.issubset(s, [1, 2, 3]), lambda s: set.issubset(s), lambda s: set.copy(s),
        lambda s: set.update(s, [4]), lambda s: set.intersection(s, [1]), lambda s: set.clear(s), lambda s: set.pop({3}), lambda s: set.__contains__(s, 1),
        lambda s: set.isdisjoint(s, [1], [2]), lambda s: frozenset.union(s, [1]), lambda s: frozenset.union(frozenset([1]), [2]),
        lambda s: frozenset.copy(frozenset([1])), lambda s: frozenset.issubset(frozenset([1]), [1]), lambda s: frozenset.add,
    ])
    run("frozenset", lambda: Fixed([1, 2]), [
        lambda s: s.union([3]), lambda s: s.union(s), lambda s: s.intersection([1]), lambda s: s.difference([1]), lambda s: s.symmetric_difference([1, 9]),
        lambda s: s.copy(), lambda s: type(s.copy()).__name__, lambda s: s.issubset([1, 2]), lambda s: s.issuperset([5]), lambda s: s.isdisjoint([5]),
        lambda s: s.__contains__(1), lambda s: s.__len__(), lambda s: s.add(1), lambda s: s.union(5), lambda s: s.s_union([4]), lambda s: s.s_has(1),
        lambda s: s.difference(), lambda s: s.difference([1], [2]),
    ])


def tuples():
    run("tuple", lambda: Pair([1, 2, 1]), [
        lambda s: s.count(1), lambda s: s.count(9), lambda s: s.count(), lambda s: s.index(2), lambda s: s.index(1, 1), lambda s: s.index(1, 1, 2),
        lambda s: s.index(9), lambda s: s.index(), lambda s: s.__getitem__(0), lambda s: s.__getitem__(-1), lambda s: s.__getitem__(9),
        lambda s: s.__getitem__(slice(0, 2)), lambda s: s.__getitem__("a"), lambda s: s.__contains__(2), lambda s: s.__len__(), lambda s: list(s.__iter__()),
        lambda s: s.s_count(1), lambda s: s.s_index(2), lambda s: s.s_index(9), lambda s: s.s_get(1), lambda s: s.s_get(9), lambda s: s.s_len(),
        lambda s: list(s.s_iter()), lambda s: s.s_wrong(), lambda s: tuple.count(s, 1), lambda s: tuple.index(s, 2), lambda s: tuple.__getitem__(s, 1),
        lambda s: tuple.count((1, 1), 1), lambda s: tuple.count([], 1), lambda s: tuple.count(s), lambda s: tuple.count(), lambda s: s.count(1, 2),
    ])


def texts():
    run("str", lambda: Text("abcab"), [
        lambda s: s.startswith("ab"), lambda s: s.startswith(("x", "a")), lambda s: s.startswith("b", 1), lambda s: s.startswith("b", 1, 1),
        lambda s: s.startswith(5), lambda s: s.startswith(), lambda s: s.endswith("ab"), lambda s: s.endswith("x"), lambda s: s.find("b"),
        lambda s: s.find("b", 2), lambda s: s.find("x"), lambda s: s.find(5), lambda s: s.count("a"), lambda s: s.count("a", 1), lambda s: s.count(""),
        lambda s: s.split("c"), lambda s: s.split(), lambda s: s.rsplit("c"), lambda s: s.join(["1", "2"]), lambda s: s.join("xy"), lambda s: s.join([1]),
        lambda s: s.replace("a", "z"), lambda s: s.replace("a", "z", 1), lambda s: s.upper(), lambda s: s.strip("a"), lambda s: s.strip(),
        lambda s: s.partition("c"), lambda s: s.encode(), lambda s: s.isalpha(), lambda s: s.zfill(8), lambda s: s.center(9, "*"), lambda s: s.index("x"),
        lambda s: s.removeprefix("ab"), lambda s: s.removesuffix("ab"), lambda s: s.title(), lambda s: s.__len__(), lambda s: s.upper(1),
        lambda s: s.startswith(Text("ab")), lambda s: s.find(Text("c")), lambda s: s.split(Text("c")), lambda s: s.s_startswith("ab"),
        lambda s: s.s_find("c"), lambda s: s.s_split("c"), lambda s: s.s_upper(), lambda s: s.s_len(), lambda s: s.s_wrong(), lambda s: s.s_wrong_none(),
        lambda s: str.startswith(s, "ab"), lambda s: str.find(s, "c"), lambda s: str.upper(s), lambda s: str.startswith("xy", "x"),
        lambda s: str.find(5, "c"), lambda s: str.find(), lambda s: str.find(s), lambda s: str.count("aa", "a"), lambda s: str.join(s, ["1", "2"]),
    ])
    run("bytes", lambda: Data(b"abcab"), [
        lambda s: s.decode(), lambda s: s.decode("ascii"), lambda s: s.find(b"c"), lambda s: s.find(98), lambda s: s.startswith(b"ab"), lambda s: s.split(b"c"),
        lambda s: s.hex(), lambda s: s.upper(), lambda s: s.count(b"a"), lambda s: s.join([b"1", b"2"]), lambda s: s.replace(b"a", b"z"), lambda s: s.index(b"x"),
        lambda s: s.s_decode(), lambda s: s.s_find(b"c"), lambda s: s.s_wrong(), lambda s: bytes.decode(s), lambda s: bytes.find(s, b"c"),
    ])
    run("bytearray", lambda: Bytes(b"abc"), [
        lambda s: s.append(100), lambda s: s.append(300), lambda s: s.extend(b"de"), lambda s: s.pop(), lambda s: s.pop(0), lambda s: s.insert(0, 65),
        lambda s: s.reverse(), lambda s: s.find(b"c"), lambda s: s.decode(), lambda s: s.clear(), lambda s: s.remove(98), lambda s: s.copy(),
        lambda s: s.s_append(100), lambda s: s.s_pop(), lambda s: bytearray.append(s, 100),
    ])


def numbers():
    run("int", lambda: Number(10), [
        lambda s: s.bit_length(), lambda s: s.bit_count(), lambda s: s.to_bytes(2, "big"), lambda s: s.to_bytes(2, "big", signed=True), lambda s: s.to_bytes(),
        lambda s: s.is_integer(), lambda s: s.as_integer_ratio(), lambda s: s.conjugate(), lambda s: s.__add__(1), lambda s: s.__add__("a"),
        lambda s: s.bit_length(1), lambda s: s.s_bits(), lambda s: s.s_add(5), lambda s: s.s_wrong(), lambda s: int.bit_length(s), lambda s: int.__add__(s, 1),
        lambda s: int.bit_length("a"),
    ])
    run("float", lambda: Real(2.5), [
        lambda s: s.is_integer(), lambda s: s.hex(), lambda s: s.as_integer_ratio(), lambda s: s.conjugate(), lambda s: s.__add__(1), lambda s: s.s_whole(),
        lambda s: s.s_wrong(), lambda s: s.is_integer(1), lambda s: float.is_integer(s), lambda s: float.hex(s),
    ])


class Upper:
    """A mixin before the builtin base."""

    def get(self, key, default=None):
        return "mixin %r" % (key,)

    def append(self, item):
        super().append(item * 2)


class Later:
    """A mixin after it: the builtin type answers first."""

    def get(self, key):
        return "later"

    def extra(self):
        return "extra"


class Mixed(Upper, Table):
    pass


class MixedItems(Upper, Items):
    pass


class After(dict, Later):
    pass


class Child(Table):
    def get(self, key, default=None):
        return ("child", super().get(key, default))


class Grandchild(Child):
    def get(self, key, default=None):
        return ("grandchild", super().get(key, default))


class Hooked(dict):
    def __getattribute__(self, name):
        if name == "get":
            return lambda key: "hook %r" % (key,)
        return super().__getattribute__(name)


class Asked(dict):
    def __getattr__(self, name):
        return "asked " + name


class Default(dict):
    def __missing__(self, key):
        return "missing %r" % (key,)

    def read(self, key):
        return super().__getitem__(key)


class Slotted(list):
    __slots__ = ("append",)


def read(value, key):
    return value.get(key)


def push(value, item):
    return value.append(item)


def selection():
    """What the class or the instance defines comes before the builtin's."""
    for value in (Mixed({1: 2}), After({1: 2}), Child({1: 2}), Grandchild({1: 2}), Hooked({1: 2}), Asked({1: 2})):
        print("select", type(value).__name__, read(value, 1), read(value, 1), read(value, 5))
    print(After({}).extra(), Asked({}).other)
    mixed = MixedItems([1])
    push(mixed, 4)
    print(mixed)
    print(Default({1: 2}).read(1), Default({1: 2}).read(3), Default({1: 2}).get(3), Default({1: 2}).__getitem__(3), dict.__getitem__(Default(), 4))
    table = Table({1: 2})
    print(read(table, 1), read(table, 1))
    table.get = lambda key: "own %r" % (key,)
    print(read(table, 1), read(Table({1: 3}), 1))
    del table.get
    print(read(table, 1))
    Table.get = lambda self, key: "class %r" % (key,)
    print(read(table, 1), read(Mixed({1: 2}), 1), table.s_get(1))
    dict_get = dict.get
    Table.get = dict_get
    print(read(table, 1), table.s_get(1))
    Table.get = property(lambda self: lambda key: "property %r" % (key,))
    print(read(table, 1))
    del Table.get
    print(read(table, 1), read(table, 7), table.s_get(1))
    slotted = Slotted([1])
    try:
        push(slotted, 2)
    except AttributeError as error:
        print("AttributeError", error)
    slotted.append = lambda item: ("slot", item)
    print(push(slotted, 2), slotted, list.append(slotted, 3), slotted)


def rebased():
    """super() follows the MRO that the class has now."""
    class Loud(dict):
        def get(self, key, default=None):
            return ("loud", dict.get(self, key, default))

    class Quiet(dict):
        pass

    class Moved(Quiet):
        def get(self, key, default=None):
            return super().get(key, default)

    value = Moved({1: 2})
    print(value.get(1), value.get(1), value.get(3))
    Moved.__bases__ = (Loud,)
    print(value.get(1), value.get(3))
    Moved.__bases__ = (Quiet,)
    print(value.get(1), value.get(3))
    Quiet.get = lambda self, key, default=None: ("quiet", key)
    print(value.get(1))
    del Quiet.get
    print(value.get(1))
    for number in range(4):
        # A class at the address of a class that is gone has its own answers.
        class Fresh(dict):
            def get(self, key, default=None):
                return (number, super().get(key, default))
        if number % 2:
            Fresh.setdefault = lambda self, key, default=None: "fresh"
        fresh = Fresh({number: number})
        print(fresh.get(number), fresh.setdefault(number, 7))


def bound():
    """A method kept in a name goes on with its receiver."""
    table = Table({1: 2})
    get, keys, pop = table.get, table.keys, table.pop
    print(get(1), get(5), get(5, 6), list(keys()), pop(1), table, get.__self__ is table, get.__name__, get == table.get)
    items = Items()
    push_one, count = items.append, items.count
    for item in (1, 1, 2):
        push_one(item)
    print(items, count(1), push_one.__self__ is items)
    for call, value in ((lambda: get(), table), (lambda: get(1, 2, 3), table), (lambda: push_one(), items), (lambda: keys(1), table), (lambda: get([]), table)):
        try:
            call()
        except TypeError as error:
            print(failure(value, error))
    del value
    del table
    print(get(5, "kept"))
    print(list(map(Table({1: "a", 2: "b"}).get, [1, 2, 3])), sorted([2, 1, 3], key=Table({1: 9, 2: 5, 3: 7}).get), list(filter(Names([1, 3]).__contains__, range(5))))
    print(max(Table(a=1, b=3), key=Table(a=1, b=3).get), [*map(Text("abcabc").count, "abz")])


class Index:
    def __init__(self, value):
        self.value = value

    def __index__(self):
        return self.value


def exact():
    """The builtin types' own methods, kept in a name and called with every kind of argument."""
    for method in ([3, 1].pop, {1: 1}.pop, {1}.pop, [3, 1].append, {1}.add, {1}.symmetric_difference, {}.popitem, (1, 2).__getitem__, [1].insert,
                   [1, 2].remove, frozenset([1]).union, [1].sort, {}.setdefault, {}.get, {}.keys, {}.update, {1}.__contains__, [1].__getitem__, [1].__len__):
        for call in (lambda: method("a", "a", "a"), lambda: method(x=1), lambda: method("a"), lambda: method()):
            try:
                print(method.__name__, shown(call()))
            except Exception as error:
                print(method.__name__, type(error).__name__, error)
    for index in (Index(0), Index(-1), True, 1.5, 10 ** 30, Index("a")):
        for pop in ([3, 1].pop, Items([3, 1]).pop):
            try:
                print("pop", pop(index))
            except Exception as error:
                print("pop", type(error).__name__, error)


class Base:
    plain = 1

    def method(self):
        return "method"

    def other(self):
        return "other"


class Shadow(Base):
    __slots__ = ("plain", "method")


class Asking(Shadow):
    def __getattr__(self, name):
        return "asked " + name


class Below(Shadow):
    def method(self):
        return "below"


class SlottedTable(dict):
    __slots__ = ("get", "own")


def shadowing():
    """An empty slot hides what the bases have under its name."""
    for value in (Shadow(), Asking(), Below(), SlottedTable({1: 2}), Slotted([1])):
        for name in ("plain", "method", "other", "get", "own", "append", "keys"):
            try:
                found = getattr(value, name)
                print("slot", type(value).__name__, name, "found" if callable(found) else found, hasattr(value, name))
            except AttributeError as error:
                print("slot", error)
    value = Shadow()
    value.plain, value.method = 5, lambda: "own"
    print(value.plain, value.method(), value.other())
    del value.plain, value.method
    print(getattr(value, "plain", None), getattr(value, "method", None))
    table = SlottedTable({1: 2})
    table.get = lambda key: ("own", key)
    print(read(table, 1), dict.get(table, 1), table[1])


class Dropping:
    """A key whose comparison lets go of the container."""

    holder = None

    def __init__(self, number, act=None):
        self.number = number
        self.act = act

    def __hash__(self):
        return 7

    def __eq__(self, other):
        for one in (self, other):
            if isinstance(one, Dropping) and one.act is not None:
                act, one.act = one.act, None
                act()
        return isinstance(other, Dropping) and self.number == other.number

    def __repr__(self):
        return "D%d" % self.number


class Gone(Table):
    def __del__(self):
        print("table gone")


METHOD = None
TABLE = None


def forget_method():
    global METHOD
    METHOD = None


def forget_table():
    global TABLE
    TABLE = None


def let_go_of_method():
    """The call itself keeps the method and the receiver that it began with."""
    global METHOD, TABLE
    METHOD = Gone({Dropping(1): "one"}).get
    print("method", METHOD(Dropping(1, forget_method)), METHOD)
    TABLE = Gone({Dropping(1): "one"})
    print("receiver", TABLE.get(Dropping(1, forget_table)), TABLE)
    TABLE = Gone({Dropping(1): "one"})
    print("default", TABLE.pop(Dropping(2, forget_table), "none"), TABLE)
    TABLE = Items([Dropping(1), Dropping(2)])
    print("list", TABLE.count(Dropping(2, forget_table)), TABLE)

    def inner():
        nonlocal kept
        kept = None

    kept = Gone({Dropping(3): "three"})
    print("cell", kept.get(Dropping(3, inner)), kept)


def dropped():
    holder = []

    def forget():
        holder.clear()

    def fill():
        holder[0][Dropping(5)] = 5

    holder.append(Gone({Dropping(1): "one", Dropping(2): "two"}))
    print("get", holder[0].get(Dropping(2, forget)))
    holder.append(Gone({Dropping(1): "one"}))
    print("pop", holder[0].pop(Dropping(1, forget)))
    holder.append(Gone({Dropping(1): "one"}))
    print("setdefault", holder[0].setdefault(Dropping(3, forget), "three"))
    table = Table({Dropping(1): "one", Dropping(2): "two"})
    holder.append(table)
    print("grow", table.get(Dropping(2, fill)), len(table))
    holder.clear()
    items = Items([Dropping(1), Dropping(2), Dropping(3)])
    items.append(Dropping(4, items.clear))
    print("count", items.count(Dropping(9)), "left", items)
    items = Items([Dropping(1, None), Dropping(2)])
    print("remove", items.remove(Dropping(2)), items)
    try:
        Items([Dropping(1)]).index(Dropping(2))
    except ValueError as error:
        print("ValueError", str(error)[:30])

    let_go_of_method()

    def fail():
        raise RuntimeError("compare")

    for call in (lambda: Table({Dropping(1): 1}).get(Dropping(1, fail)), lambda: Items([Dropping(1)]).count(Dropping(1, fail)),
                 lambda: Names([Dropping(1)]).add(Dropping(1, fail)), lambda: Names([Dropping(1)]).discard(Dropping(1, fail)),
                 lambda: Pair([Dropping(1)]).index(Dropping(1, fail)), lambda: Table({Dropping(1): 1}).pop(Dropping(1, fail), 5),
                 lambda: Table({Dropping(1): 1}).setdefault(Dropping(1, fail), 5)):
        try:
            print("no error", call())
        except RuntimeError as error:
            print("RuntimeError", error)


def library():
    counter = collections.Counter("abca")
    print(counter.get("a"), counter.get("z"), counter.pop("a"), counter.pop("z", 0), sorted(counter.items()), counter.setdefault("q", 4), counter.most_common(1))
    ordered = collections.OrderedDict([(1, 2), (3, 4)])
    ordered.move_to_end(1)
    print(list(ordered.items()), ordered.get(3), ordered.pop(3), ordered.popitem(), ordered, ordered.setdefault(5, 6), ordered.copy())
    default = collections.defaultdict(list, {1: [2]})
    print(default.get(1), default.get(9), default.setdefault(9, 3), default.pop(9), default[4], default, default.copy())
    default.update({7: 8})
    print(sorted(default.keys()), len(default.values()))
    Point = collections.namedtuple("Point", "x y")
    print(Point(1, 2).index(2), Point(1, 1).count(1), Point(1, 2).__getitem__(0), Point(3, 4)._replace(x=5))


lists()
dicts()
sets()
tuples()
texts()
numbers()
selection()
rebased()
bound()
dropped()
library()
exact()
shadowing()
