"""What is no float where the annotation says one: the error, and who still has the object."""
from __future__ import annotations

from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

OBJECTS = r'''
class Bad:
    def __del__(self): print("gone")

class Point:
    def __init__(self, x: float): self.x = x

def first(values: list[float]):
    total = 1.5
    total = total + values[0]
    return total
def named(values: dict[str, float]):
    total = 1.5
    total += values["k"]
    return total
def pair(values: tuple[float, ...]):
    return values[0] * 2.0 + values[1]
def most(values: list[float]):
    high = 0.0
    for index in range(len(values)):
        if values[index] > high: high = values[index]
    return high
def field(point: Point):
    return point.x + 1.0
def twice(point: Point):
    wide = point.x * 2.0
    print("went on")
    return wide

def run(function, *given):
    try: print(function(*given))
    except (TypeError, OverflowError) as error: print(type(error).__name__)
    for value in given:
        if type(value) in (list, dict): value.clear()
    print("end")

run(first, [Bad()])
run(named, {"k": Bad()})
run(pair, (1.0, Bad()))
run(pair, (Bad(), 1.0))
for value in (10 ** 400, -10 ** 400, 2 ** 70, True, False, 7, 0, 0.0, -0.0, 2.5, "x", None):
    run(first, [value]); run(named, {"k": value}); run(pair, (value, 1.0))
run(most, [1.0, 3.0, 0.5, 2.5]); run(most, [0.0, -0.0]); run(most, [])
def put(point, value): point.x = value
point = Point(1.0)
for value in (1.0, 3, True, 0, 0.0, 10 ** 400, -10 ** 400, 2 ** 70, 1.0):
    put(point, value)
    run(field, point); run(twice, point)
'''


def test_an_object_that_is_no_number_is_given_back(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, OBJECTS)
