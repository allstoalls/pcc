"""A variable of the module that holds a number at one time and something else at another."""
from __future__ import annotations

from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

MODULE = r'''
x = 1.5
print(x)
x = 3
print(x)
x = True
print(x)
flag = True
flag = 5
print(flag)
z = 1.5
for i in range(2): z = i
print(z)
def dynv(): return [2j][0]
y = 1.5
y = dynv()
print(y)
q = 1.5
if y: q = dynv()
print(q)
'''

FUNCTIONS = r'''
g = 1.5
h = True
k = 2.5
def s1():
    global g
    g = 3
def s2():
    global h
    h = 7
def s3():
    global k
    k = True
s1(); print(g)
s2(); print(h)
s3(); print(k)
glob = 1.5
other = 1.5
third = 2.5
fourth = 2.5
flag = True
count = 3
def s(x):
    global glob
    glob = x
def t(x):
    global other
    other += x
def u(x):
    global third
    third = third * x
def w(x):
    global flag
    flag |= x
def c(x):
    global count
    count *= x
def outer(x):
    def inner():
        global fourth
        fourth -= x
    inner()
class R:
    def __rsub__(self, o): return [o]
s(2j); print(glob)
t(2j); print(other)
u(1j); print(third)
outer(R()); print(fourth)
w(6); print(flag)
c("ab"); print(count)
try: t("a")
except TypeError as e: print(e)
def nl(x):
    a = 1.5; b = 1.5
    def inner():
        nonlocal a, b
        a += x; b = b - x
    inner()
    return a, b
print(nl(2j), nl(2.5))
def unb(x):
    for i in range(2):
        if i: tot += x
        else: tot = 1.5
    return tot
print(unb(2j))
def co(x):
    with open("/dev/null") as f:
        tot = 1.5; tot += x
    return tot
print(co(2j))
class C:
    v = 1.5
    v += 2.5
    w = 1.5
    w += [2j][0]
print(C.v, C.w)
m = 1.5
m += [2j][0]
print(m)
def gen(x):
    t = 1.5
    t += x
    yield t
    t += x
    yield t
print(list(gen(2j)))
def ann(x):
    t: float = 1.5
    t += x
    return t
print(ann(2j))
start = None
def begin():
    global start
    start = 2.5
print(start); begin(); print(start); start = 7; print(start)
many = 1
def take():
    global many
    for many in (1, 2.5, "last"): print(many, end=" ")
    with open("/dev/null") as many: pass
    print(many.closed)
take()
class Holder:
    def method(self, x):
        global held
        held = x
held = False
Holder().method([1]); print(held)
Holder().method(3); print(held + 1)
steps = 0
def step():
    global steps
    steps += 1
    return steps
for _ in range(3): step()
print(steps, type(steps).__name__)
rate = 0.5
def faster():
    global rate
    rate *= 2.0
    return rate
faster(); faster(); print(rate, type(rate).__name__)
'''


def test_statements_of_the_module(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, MODULE)


def test_functions_that_declare_it_global(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, FUNCTIONS)
