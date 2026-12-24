import itertools
from itertools import chain, combinations, product


class Index:
    def __init__(self, *shape):
        self._iter = product(*map(range, shape))

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._iter)


it = Index(2, 2)
print(next(it), list(it))
p = product([1, 2], "ab")
print(next(p), next(p))
print(next(itertools.product(range(2), repeat=2)))
c = combinations([1, 2, 3], 2)
print(next(c), list(c))
for r in range(5):
    print(r, list(combinations("abcd", r)), list(itertools.combinations_with_replacement("abc", r)))
print(list(combinations("", 0)), list(combinations("", 1)), list(itertools.combinations_with_replacement("", 0)), list(itertools.combinations_with_replacement("", 2)))
print(next(itertools.permutations([1, 2])))
print(iter(p) is p, list(itertools.product()), list(itertools.product([], [1])))
longest = itertools.zip_longest([1], [2, 3])
print(next(longest), list(longest))
print(next(itertools.chain.from_iterable([[1], [2]])), next(chain([5])))
print(list(itertools.pairwise([1, 2, 3])), list(itertools.pairwise([1])), list(itertools.pairwise([])))
print(list(itertools.batched("abcde", 2)), list(itertools.batched("", 2)))
print(list(itertools.islice(itertools.cycle([7, 8]), 5)), list(itertools.cycle([])), next(itertools.accumulate([1, 2])))
print(list(itertools.compress("abc", [0, 1, 1])), list(itertools.filterfalse(lambda x: x % 2, range(5))), list(itertools.filterfalse(None, [0, 1, ""])))
a, b = itertools.tee([1, 2])
print(next(a), list(b), list(a), list(a))
first, second, third = itertools.tee(itertools.count(3), 3)
print(next(first), next(first), next(second), next(third), next(third), next(third), next(first), itertools.tee([], 0))
for call in (lambda: combinations([1], -1), lambda: itertools.tee([1], -1), lambda: itertools.batched([1], 0),
             lambda: list(itertools.batched("abc", 2, strict=True)), lambda: combinations(5, 2)):
    try:
        print(call())
    except (TypeError, ValueError) as error:
        print(type(error).__name__, error)

# The types, their constructors and what they leave of their sources.
import copy
import inspect
import sys
import weakref


def attempt(call):
    try:
        result = call()
        print(result)
    except Exception as error:
        print(type(error).__name__, error)


NAMES = ("accumulate", "batched", "chain", "combinations", "combinations_with_replacement", "compress", "count",
         "cycle", "dropwhile", "filterfalse", "groupby", "islice", "pairwise", "permutations", "product", "repeat",
         "starmap", "takewhile", "zip_longest")
for name in NAMES:
    kind = getattr(itertools, name)
    print(kind, kind.__doc__.splitlines()[0], kind.__module__, type(kind).__name__, issubclass(kind, itertools.count))


class Source:
    """An iterator that records what is read from it."""

    def __init__(self, values, error=None):
        self.values = list(values)
        self.read = []
        self.error = error

    def __iter__(self):
        return self

    def __next__(self):
        if not self.values:
            raise self.error or StopIteration
        value = self.values.pop(0)
        self.read.append(value)
        return value


class Seven:
    def __index__(self):
        return 7

    def __repr__(self):
        return "Seven()"


for args in ((3,), (1, 4), (None,), (2, None), (0, 9, 3), (None, None, None), (0,), (4, 2), (1, 8, 20), (0, Seven()),
             (Seven(),), (-1,), (-1, 3), (1, -2), (1, 5, 0), (1, 5, -1), ("a",), (1, "a"), ("a", 1), (1, 2, "a"),
             (sys.maxsize,), (sys.maxsize + 1,), (sys.maxsize, sys.maxsize), (0, sys.maxsize, sys.maxsize), (True,)):
    source = Source(range(10))
    attempt(lambda: (args, list(itertools.islice(source, *args)), source.read))
for call in (lambda: itertools.islice([1]), lambda: itertools.islice([1], 1, 2, 3, 4), lambda: itertools.islice([1], stop=2),
             lambda: itertools.islice(5, 1), lambda: itertools.batched([1], "a"), lambda: itertools.batched([1], 1.5),
             lambda: itertools.repeat(1, "a"), lambda: itertools.repeat(1, None), lambda: itertools.product([1], repeat=-1),
             lambda: itertools.product([1], repeat="a"), lambda: itertools.product([1], repeat=1 << 62),
             lambda: itertools.permutations([1], "a"), lambda: itertools.permutations([1], -1),
             lambda: itertools.count("a"), lambda: itertools.count(1, None), lambda: itertools.tee([1], "a"),
             lambda: itertools.combinations_with_replacement([1], -1), lambda: itertools.starmap(max, 5),
             lambda: list(itertools.starmap(max, [5])), lambda: itertools.zip_longest([1], 5),
             lambda: itertools.accumulate(5), lambda: itertools.groupby(5), lambda: itertools.chain(5),
             lambda: next(itertools.chain(5)), lambda: itertools.chain.from_iterable(5), lambda: itertools.cycle(5)):
    try:
        shown = call()
        print(type(shown).__name__)
    except Exception as error:
        print(type(error).__name__, error)

counter = itertools.count(5)
print(counter, next(counter), counter, itertools.count(), itertools.count(2.5, 0.5), itertools.count(1, 2), itertools.count(step=-1),
      itertools.count(True), next(itertools.count(True)), itertools.count(0, True), next(itertools.count(1.5, 2)))
big = itertools.count(sys.maxsize - 1)
print(next(big), next(big), next(big), big)
again = itertools.repeat("x", 3)
print(again, again.__length_hint__(), next(again), again, list(again), again, itertools.repeat(None), itertools.repeat(1, -5),
      itertools.repeat(object=1, times=2))
attempt(itertools.repeat(1).__length_hint__)
print(list(map(pow, range(5), itertools.repeat(2))), list(zip(itertools.repeat(0, 2), "abc")))

# groupby is lazy: a group reads the source and ends when the next one starts.
source = Source("aabbbc")
groups = itertools.groupby(source)
key, first = next(groups)
print(key, next(first), source.read)
key, second = next(groups)
print(key, list(first), next(second), source.read)
print([(key, list(group)) for key, group in groups], list(second), type(second))
print([(key, list(group)) for key, group in itertools.groupby([1, 3, 2, 4, 5], key=lambda value: value % 2)])
kept = [(key, group) for key, group in itertools.groupby("aab")]
print([(key, list(group)) for key, group in kept])
nan = float("nan")
print([len(list(group)) for key, group in itertools.groupby([nan, nan, 1])])

# product, combinations and permutations are lazy in their results, not in their pools.
source = Source([1, 2])
pairs = itertools.product(source, repeat=2)
print(source.read, next(pairs), list(pairs), list(pairs), list(itertools.product("ab", repeat=0)))
endless = itertools.product(range(1000), repeat=20)
print(next(endless)[-2:], next(endless)[-2:])
print(list(itertools.permutations("abc")), list(itertools.permutations("abc", 2)), list(itertools.permutations("ab", 3)),
      list(itertools.permutations("", 0)), len(list(itertools.permutations(range(6), 4))))
print(list(itertools.combinations_with_replacement("ab", 3)), list(itertools.combinations(range(4), 4)))

# What is read, and what an error leaves.
source = Source([1, 2, 3, 4, 5, 6])
print(list(itertools.takewhile(lambda value: value < 3, source)), source.read)
print(list(itertools.dropwhile(lambda value: value < 5, source)), source.read)
taken = itertools.takewhile(lambda value: value < 2, [1, 5, 1])
print(list(taken), list(taken))
data, selectors = Source("abcdef"), Source([1, 0, 1])
print(list(itertools.compress(data, selectors)), data.read)
source = Source([1, 2, 3], ValueError("broken"))
for make in (lambda s: itertools.batched(s, 2), itertools.pairwise, itertools.accumulate, itertools.cycle,
             lambda s: itertools.zip_longest(s, [1]), lambda s: itertools.chain(s, "z"),
             lambda s: itertools.islice(s, None), lambda s: itertools.tee(s)[1]):
    iterator = make(Source([1, 2, 3], ValueError("broken")))
    got = []
    for _ in range(6):
        try:
            got.append(next(iterator))
        except (StopIteration, ValueError) as error:
            got.append(repr(error))
    print(got)
print(list(itertools.accumulate([1, 2, 3], lambda a, b: a * 10 + b, initial=7)), list(itertools.accumulate([], initial=0)),
      list(itertools.accumulate([], initial=None)), list(itertools.accumulate(["a", "b"])))
print(list(itertools.zip_longest("ab", "c", "", fillvalue="-")), list(itertools.zip_longest()), list(itertools.starmap(pow, [(2, 3), [3, 2]])))
print(list(itertools.chain.from_iterable(["ab", "", "c"])), list(chain()), itertools.chain[int])
print(list(itertools.batched("abcde", n=5, strict=True)), list(itertools.filterfalse(bool, [0, 1, [], [2]])))

# tee
source = Source(range(5))
left, right = itertools.tee(source)
print(next(left), next(left), source.read, list(right), next(left), source.read, type(left))
third = copy.copy(left)
fourth, = itertools.tee(left, 1)
print(list(left), list(third), list(fourth), itertools.tee([1], 0), weakref.ref(left)() is left)
left, right = itertools.tee(range(200))
print(sum(left), sum(right), next(left, None))


class Again:
    """An iterator that reads its own tee."""

    def __iter__(self):
        return self

    def __next__(self):
        return next(self.branch)


loop = Again()
loop.branch, _other = itertools.tee(loop)
attempt(lambda: next(loop.branch))


class Named(itertools.count):
    def label(self):
        return "named " + str(next(self))


class Pairs(itertools.chain):
    pass


named = Named(3)
print(named, named.label(), next(named), isinstance(named, itertools.count), list(Pairs("ab", "c")), type(Pairs.from_iterable(["a"])))
for name in ("count", "groupby", "product", "accumulate", "batched", "permutations", "chain", "cycle", "zip_longest"):
    print(name, inspect.signature(getattr(itertools, name)))
