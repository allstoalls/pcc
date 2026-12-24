"""Definitions under decorators that are methods of a value, a local or a loop's object."""


class R:

    def __init__(self):
        self.fs = []

    def push(self, f):
        self.fs.append(f)
        return f

    def twice(self, f):
        return lambda *a: (f(*a), f(*a))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


st = R()


@st.push
def a():
    return 'a'


if st:

    @st.push
    def b():
        return 'b'

    @st.twice
    def b2():
        return 'b2'
    print(b(), b2())
with R() as sw:

    @sw.push
    def c():
        return 'c'

    @sw.twice
    def c2(x):
        return x
    print(c(), c2(3), len(sw.fs))
with R() as sw:

    @sw.push
    def d(t, v, tb):
        print('push', t)
        return True
    print(len(sw.fs))
for i in range(2):

    @st.push
    def e():
        return i
print([f() for f in st.fs], len(st.fs))


def outer(f):
    return lambda g: ('outer', f(g))


@outer
def deco(g):
    return g()


@deco
def x():
    return 1


print(x)


def h():

    @deco
    def y():
        return 2
    return y


print(h())
if True:

    def plain(f):
        return f

    @outer
    def deco2(g):
        return g()

    @deco2
    def z():
        return 3
    print(z)


class C:

    @deco
    def m():
        return 4


print(C.m)
try:

    @outer
    def deco3(g):
        return g()
finally:

    @deco3
    def w():
        return 5
print(w)
