"""A list comprehension walks a list, a tuple or bytes by place, and its list takes the values over."""

from tests.python.cpython_comparison import run_both

SOURCE = '''
import gc
class D:
    live = 0
    def __init__(self, n): self.n = n; D.live += 1
    def __del__(self): D.live -= 1
    def __repr__(self): return "D%s" % (self.n,)
def names(x): return [v for v in x]
def made(x): return [D(v) for v in x]
def pairs(x): return [(v, v) for v in x if v != 2]
def nested(x): return [[w for w in v] for v in x]
def keyed(x): return {v: [v] for v in x}, len({v for v in x})
def crossed(x, y): return [(a, b) for a in x for b in y]
def unpacked(x): return [a + b for a, b in x]
def grows(x): return [x.append(v + 10) or v for v in x if len(x) < 8]
def shrinks(x): return [x.pop() for v in x]
class Seq(list):
    def __iter__(self): return iter("own")
class Tup(tuple):
    def __iter__(self): return iter("tup")
class Old:
    def __getitem__(self, i):
        if i == 3: raise IndexError
        return i
class Bad:
    def __iter__(self): return self
    def __next__(self): raise KeyError("next")
def gen():
    yield 1
    yield 2
    return 9
for f in (names, made, pairs, keyed):
    for x in ([1, 2, 3], (1, 2, 3), b"\\x01\\x02\\x03", "ab", range(3), {1: 2}, {4}, gen(), Seq([1]), Tup((1,)), Old(), [], ()):
        print(f.__name__, f(x))
for x in (None, 5, Bad(), object()):
    try: print(names(x))
    except (TypeError, KeyError) as e: print(type(e).__name__, str(e).split(" at ")[0])
print(nested([(1, 2), [3], b"4", "56"]), crossed((1, 2), ["a", "b"]), unpacked(([1, 2], (3, 4))))
print(grows([1, 2, 3]), shrinks([1, 2, 3, 4]))
def fails(x): return [10 // v for v in x]
def keeps(x): return [D(1 // v) for v in x]
for f in (fails, keeps):
    for x in ([5, 0, 1], (5, 0, 1)):
        try: print(f(x))
        except ZeroDivisionError as e: print("Z", e)
gc.collect(); print(D.live)
kept = made([7, 8]); print(kept, D.live); del kept; gc.collect(); print(D.live)
def inside(x):
    for v in [w * 2 for w in x]: yield [v for _ in (1, 2)]
print(list(inside((1, 2))))
print([(lambda: v)() for v in (1, 2)], [v for v in (1, 2) for v in (v, v)])
total = [0]
def spoils(t):
    out = [v for v in t]; t = None
    return out
print(spoils((D(1), D(2))), D.live)
print([v for v in (True, None, 1.5, "s", 10**30)])
big = names(tuple(range(1000))); print(len(big), big[999], names([str(i) for i in range(40)])[-1])
'''


def test_comprehensions_answer_as_cpython(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, SOURCE)
