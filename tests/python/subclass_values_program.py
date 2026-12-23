"""Library functions given instances of str, int and float subclasses."""
import heapq
import json
import struct


class Text(str):
    def __repr__(self):
        return "Text!"


class Real(float):
    def __repr__(self):
        return "Real!"


class Whole(int):
    def __repr__(self):
        return "Whole!"

    def __str__(self):
        return "whole"


class Failing:
    def __float__(self):
        raise TypeError("no float")

    def __index__(self):
        raise TypeError("no index")


class Plain:
    pass


def attempt(action, *args):
    try:
        return repr(action(*args))
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


print(json.dumps([Real(2.25), Whole(3), {Real(1.5): 1, Whole(2): 2}, Text("x"), True, None]))
print(json.dumps([Real("inf"), float("nan"), -0.0, 1e300]), json.dumps({"b": Whole(1), "a": Real(2)}, sort_keys=True))
print(json.dumps({"k": [Real(0.1), Whole(7)]}, indent=1))
for value in (Plain(), [1, {"a": Plain()}], {Plain(): 1}, {1, 2}):
    print(attempt(json.dumps, value))

for form, value in (("<i", Failing()), ("<d", Failing()), ("<i", Plain()), ("<i", 1.5), ("<i", Whole(5)), ("<d", Real(1))):
    print(form, attempt(struct.pack, form, value))

print("text".startswith(Text("te")), "text".startswith((Text("q"), Text("t"))), "text".endswith(Text("xt")))
print(attempt("text".startswith, 1), attempt("text".startswith, (Text("q"), 1)))
print(attempt(open, Text("/nonexistent/x")), attempt(open, Plain()))
print(attempt(object.__format__, Plain(), "x"), attempt(object.__format__, [1], "x"), attempt(format, Text("x"), "d"))

words = ["pear", "fig", "apple", "kiwi", "date", "plum"]
print(heapq.nsmallest(2, words), heapq.nlargest(2, words), heapq.nsmallest(3, words, key=len),
      heapq.nlargest(3, words, key=len))
print(heapq.nsmallest(0, words), heapq.nsmallest(99, words), heapq.nlargest(1, []), heapq.nsmallest(1, iter([3, 1, 2])))
print(list(heapq.merge([1, 4, 7], [2, 5], [], [3, 6, 8])), list(heapq.merge([7, 4], [5, 2], reverse=True)),
      list(heapq.merge(["a", "ccc"], ["bb"], key=len)))
numbers = [5, 1, 8, 3, 9, 2]
heapq.heapify_max(numbers)
heapq.heappush_max(numbers, 7)
print(heapq.heappushpop_max(numbers, 4), heapq.heapreplace_max(numbers, 6), [heapq.heappop_max(numbers) for _ in range(7)])
