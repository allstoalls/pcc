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
