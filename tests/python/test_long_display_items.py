"""A long tuple or list display: its items, their lifetime and the size of its code."""
import re

import pytest

from tests.python.program_comparison import assert_same_as_cpython
from tests.python.test_lambda_constructor_roots import emit

ITEM = '''LOG = []
class Item:
    def __init__(self, n): self.n = n
    def __del__(self): LOG.append(self.n)
    def __repr__(self): return f"I{self.n}"
def make(n, bad=-1):
    if n == bad: raise ValueError(n)
    return Item(n)
def drain():
    out = LOG[:]; LOG.clear(); return out
'''


def _items(count, form):
    return ", ".join(form(i) for i in range(count))


@pytest.mark.parametrize("display", ["({})", "[{}]", "({} *p)", "[{} *p]"])
@pytest.mark.parametrize("item", ["p.a, ", "make(p), "])
def test_code_grows_with_the_length(display, item):
    def lines(count):
        source = ITEM + "def display(p):\n    return " + display.format(item * count) + "\n"
        body = re.search(r"^define [^\n]*@\"?user_\w*display\b.*?^}", str(emit(source)), re.S | re.M)
        return body.group(0).count("\n")

    assert lines(160) < 2.2 * lines(80)


def _program():
    calls = _items(20, lambda i: f"make({i}, bad)")
    some = ("'s'", "1.5", "bad", "None", "[bad]", "(bad, 2)", "len(LOG)")
    mixed = _items(20, lambda i: some[i // 3] if i % 3 == 0 else f"make({i}, bad)")
    names = _items(20, lambda i: f"(x := make({i}))" if i % 2 else "x")
    waits = _items(20, lambda i: f"await one({i})" if i % 7 == 0 else f"make({i})")
    yields = _items(20, lambda i: f"(yield {i})" if i in (2, 11) else f"make({i})")
    short = _items(6, lambda i: f"make({i}, bad)")
    powers = _items(20, lambda i: f"k ** {i * 4}")
    return ITEM + f'''
import asyncio
def tuple_calls(bad): return ({calls})
def list_calls(bad): return [{calls}]
def tuple_star(bad): return ({calls}, *(make(i, bad) for i in range(20, 23)))
def list_star(bad): return [{calls}, *(make(i, bad) for i in range(20, 23))]
def tuple_mixed(bad): return ({mixed})
def list_mixed(bad): return [{mixed}]
def tuple_short(bad): return ({short})
def list_short(bad): return [{short}, *[bad]]
for bad in (-1, 0, 1, 5, 19, 22):
    for display in (tuple_calls, list_calls, tuple_star, list_star, tuple_mixed, list_mixed, tuple_short, list_short):
        try:
            made = display(bad); print(display.__name__, type(made).__name__, made); del made
        except ValueError as error:
            print(display.__name__, "stopped at", error)
        print(drain())
def rebound():
    x = make(50)
    return ({names}), [{names}], x
print(rebound()); print(drain())
def integers(k): return ({powers}), [{powers}]
print(integers(3)); print(integers(-7))
def steps():
    got = ({yields})
    yield got
print(list(steps())); print(drain())
async def waits():
    async def one(i): await asyncio.sleep(0); return make(i)
    return ({waits}), [{waits}]
print(asyncio.run(waits())); print(drain())
'''


@pytest.mark.integration
def test_items_match_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    assert_same_as_cpython(tmp_path, {"main.py": _program()}, python_program_compiler, pcc_runtime_archive)
