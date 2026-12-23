import copy
import pickle

import copyprobe


class Child(copyprobe.Cell):
    def __init__(self, value=None):
        self.label = "child"


def attempt(action, *args):
    try:
        return repr(action(*args))
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


inner = [1, 2]
cell = copyprobe.Cell(inner)
for make in (copy.copy, copy.deepcopy, lambda value: pickle.loads(pickle.dumps(value))):
    made = make(cell)
    print(type(made).__name__, type(made) is copyprobe.Cell, made.values()[0], made.values()[0] is inner,
          made.values()[1] > 0)
nested = copy.deepcopy({"cells": [cell, cell], "inner": inner})
print(nested["cells"][0] is nested["cells"][1], nested["cells"][0].values()[0] is nested["inner"])
child = copy.copy(Child("kept"))
print(type(child).__name__, child.values(), child.label)
print(cell.__reduce_ex__(4)[1:], cell.__reduce_ex__(2)[0] is copyprobe.Cell)

hooked = copyprobe.Hooked(5)
print(copy.copy(hooked), copy.deepcopy(hooked), copy.deepcopy([hooked]))
plain = copyprobe.Plain()
print(attempt(copy.copy, plain), attempt(copy.deepcopy, [plain]), attempt(pickle.dumps, plain), sep="\n")

for value in (cell, hooked, plain, child, copyprobe.Cell, 5, "text"):
    print(type(value).__name__, end=" ")
print()

for repeat in (copyprobe.repeat, copyprobe.slot_repeat):
    print([repeat(value, 3) for value in ("ab", b"ab", [1], (1, 2), "")], repeat("ab", 0), repeat([1], -1),
          repeat(bytearray(b"x"), 2))
print(attempt(copyprobe.repeat, 5, 2), attempt(copyprobe.repeat, {}, 2), copyprobe.slot_repeat(5, 2))
for concat in (copyprobe.concat, copyprobe.slot_concat):
    print([concat(left, right) for left, right in (("a", "b"), (b"a", b"b"), ([1], [2]), ((1,), (2,)))])
    print(attempt(concat, "a", 1), attempt(concat, [1], (2,)), attempt(concat, (1,), [2]), sep="\n")
print(attempt(copyprobe.concat, 5, "a"), attempt(copyprobe.concat, {}, {}), copyprobe.slot_concat(5, 1))
