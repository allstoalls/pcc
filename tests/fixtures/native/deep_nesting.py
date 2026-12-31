"""Nested values too deep for the native stack, and comparisons that nest far.

The runtime's own recursion ends in a RecursionError like CPython's, not in a
crash. How deep it goes is up to the implementation, so only depths far on one
side of that are here."""
import collections
import copy
import sys
import threading

DEEP = 150000


def nested(make, depth=DEEP):
    value = make(None)
    for _ in range(depth):
        value = make(value)
    return value


class Items(list):
    pass


class Pair(tuple):
    pass


class Table(dict):
    pass


def a_list(value):
    return [value]


def a_tuple(value):
    return (value,)


def a_dict(value):
    return {1: value}


def types(value):
    return (value or int,)


def shown(work):
    try:
        return repr(work())
    except RecursionError as error:
        text = str(error)
        start, _, end = text.partition("(used ")
        return "RecursionError " + start + end.partition(")")[2].strip()


def comparisons():
    for make in (a_list, a_tuple, a_dict, lambda value: Items([value]), lambda value: Pair([value]), lambda value: Table({1: value}),
                 lambda value: slice(value)):
        yield lambda: nested(make) == nested(make)
    for make in (a_list, a_tuple, a_dict):
        yield lambda: nested(make) != nested(make)
    for make in (a_list, a_tuple, lambda value: Items([value])):
        yield lambda: nested(make) < nested(make)
    for make in (a_list, a_tuple):
        yield lambda: nested(make) >= nested(make)
    yield lambda: nested(a_list) in [nested(a_list)]
    yield lambda: [nested(a_tuple)].index(nested(a_tuple))
    yield lambda: [nested(a_tuple)].count(nested(a_tuple))


print("compare", collections.Counter(shown(work) for work in comparisons()))
for make in (a_list, a_tuple, a_dict, lambda value: Items([value]), lambda value: slice(value)):
    print("repr", shown(lambda: nested(make)), "|", shown(lambda: len(str(nested(make)))), "|", shown(lambda: len(f"{nested(make)}")))
deep_error = nested(ValueError, 4 * DEEP)  # str() of an exception needs little of the stack
print("errors", shown(lambda: deep_error), shown(lambda: len(str(deep_error))), shown(lambda: len(f"{deep_error}")))
del deep_error
print("views", shown(lambda: nested(a_dict).values()), shown(lambda: nested(a_dict).items()))
print("hash", shown(lambda: hash(nested(a_tuple))), shown(lambda: {nested(a_tuple)}), shown(lambda: {}.get(nested(a_tuple))))
print("types", shown(lambda: isinstance("a", nested(types))), shown(lambda: issubclass(str, nested(types))), isinstance(1, nested(types, 500)))


class Callable:
    pass


Callable.__call__ = Callable()
print("call", shown(Callable()))

# Containers that hold themselves.
one, two = [], []
one.append(one)
two.append(two)
print("itself", one == one, shown(lambda: one == two), shown(lambda: one < two), one, one in one)
one, two = {}, {}
one[1], two[1] = one, two
print("itself", shown(lambda: one == two), one)

# Nothing is left behind: the same works again, and smaller values as well.
for _ in range(3):
    print(shown(lambda: nested(a_list) == nested(a_list)), nested(a_list, 2000) == nested(a_list, 2000), len(repr(nested(a_tuple, 2000))),
          hash(nested(a_tuple, 2000)) == hash(nested(a_tuple, 2000)))
print("copied", copy.deepcopy(nested(a_list, 200)) == nested(a_list, 200))


def in_thread(work):
    answers = []
    thread = threading.Thread(target=lambda: answers.append(shown(work)))
    thread.start()
    thread.join()
    return answers


print("thread", in_thread(lambda: nested(a_list) == nested(a_list)), in_thread(lambda: nested(a_dict)), in_thread(lambda: hash(nested(a_tuple))))


# Methods of the program inside of nested comparisons: any depth that the
# recursion limit allows has the right answer.
class Node:
    def __init__(self, value, rest):
        self.value, self.rest = value, rest

    def __eq__(self, other):
        return (self.value, self.rest) == (other.value, other.rest)

    def __lt__(self, other):
        return [self.value, self.rest] < [other.value, other.rest]

    def __hash__(self):
        return hash((self.value, self.rest))

    def __repr__(self):
        return repr([self.value, self.rest])


def chain(length, last=0):
    node = last
    for value in range(length):
        node = Node(value, node)
    return node


for length in (10, 63, 64, 65, 66, 100, 200):
    print(length, chain(length) == chain(length), chain(length) == chain(length, 1), chain(length) != chain(length), chain(length) < chain(length, 1),
          chain(length) in [chain(length)], [chain(length)].index(chain(length)), {chain(length): length}[chain(length)], len({chain(length), chain(length)}),
          len(repr(chain(length))))


class Endless:
    def __init__(self, box):
        self.box = box

    def __eq__(self, other):
        return self.box(self) == self.box(other)

    def __lt__(self, other):
        return [self] < [other]

    def __hash__(self):
        return hash((self,))

    def __repr__(self):
        return repr((self,))


for box in (a_list, a_tuple, a_dict, lambda value: Items([value]), lambda value: value):
    print("endless", shown(lambda: Endless(box) == Endless(box)))
print("endless", shown(lambda: Endless(a_list) < Endless(a_list)), shown(lambda: hash(Endless(a_list))), shown(lambda: Endless(a_list)))


class Fails:
    def __init__(self, depth):
        self.depth = depth

    def __eq__(self, other):
        if self.depth == 0:
            raise ValueError("at the end")
        return [Fails(self.depth - 1)] == [other]


for depth in (1, 63, 64, 65, 200):
    try:
        print(Fails(depth) == Fails(depth))
    except ValueError as error:
        print(depth, error)


# Formatting stops at the first element that fails, and shows nothing.
class Unshown:
    def __repr__(self):
        raise ValueError("not shown")


class Shown:
    def __hash__(self):
        return 5

    def __repr__(self):
        print("asked")
        return "shown"


def attempt(work):
    try:
        print(work())
    except ValueError as error:
        print("ValueError", error)


for value in ([Unshown(), Shown()], (Unshown(), Shown()), {1: Unshown(), 2: Shown()}, {Unshown(): Shown()}, {Unshown()}, frozenset({Unshown()}),
              [[Unshown()], Shown()], ([Unshown()], Shown()), {1: {2: (Unshown(),)}, 2: Shown()}, Items([Unshown(), Shown()]), [Shown(), Unshown(), Shown()]):
    for way in (repr, str, print, "%s".__mod__ if type(value) is not tuple else repr, "{}".format, lambda value: f"{value}"):
        attempt(lambda: way(value))
shared = [1]
one = []
one.append((one, {1: one}, [one]))
print([shared, shared, (shared, shared)], {1: shared, 2: shared}, one, one[0], one[0][2])
holder = [[]]
holder[0].append(holder[0])
print(holder, holder[0], [holder.pop()])

# With a higher limit the functions of a program end in the same way.
limit = sys.getrecursionlimit()
sys.setrecursionlimit(5000)


def count(number):
    return 0 if number == 0 else 1 + count(number - 1)


print(count(3000), shown(lambda: count(6000)))
sys.setrecursionlimit(limit)
print(shown(lambda: count(3000)), count(500))
