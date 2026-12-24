"""contextlib: the context managers and the exit stacks."""
import contextlib, asyncio, sys, os, io, threading
from contextlib import *


def err(fn):
    try:
        print('ok', fn())
    except BaseException as e:
        print(type(e).__name__ + ': ' + str(e))


@contextmanager
def cm(a, b=2):
    """cm doc"""
    print('enter', a, b)
    try:
        yield (a + b)
    except ValueError as e:
        print('caught', e)
    finally:
        print('exit')


with cm(1) as v:
    print(v)
with cm(1, b=5):
    raise ValueError('x')


def f():
    with cm(3):
        raise KeyError('k')


err(f)
print(cm.__name__, cm.__doc__, cm.__wrapped__.__name__, type(cm(1)).__name__, cm(1).__doc__)


@cm(7)
def deco(x):
    """deco doc"""
    return x * 2


print(deco(4), deco(5), deco.__name__, deco.__doc__)


class CD(ContextDecorator):

    def __enter__(self):
        print('cd in')
        return self

    def __exit__(self, *e):
        print('cd out', e[0])
        return e[0] is ZeroDivisionError


@CD()
def g():
    return 1 / 0


print(g())


@CD()
def g2(a, *, k):
    return (a, k)


print(g2(1, k=3))


@contextmanager
def noyield():
    if 0:
        yield


err(lambda: noyield().__enter__())


@contextmanager
def twoyield():
    yield 1
    yield 2


def h():
    with twoyield():
        pass


err(h)


@contextmanager
def swallow():
    try:
        yield
    except BaseException:
        yield


def h():
    with swallow():
        raise ValueError('s')


err(h)


def h():
    with cm(1):
        raise StopIteration('si')


err(h)


def h():
    with cm(1):
        raise RuntimeError('rt') from ValueError('v')


err(h)


class Cl:

    def close(self):
        print('closed')


with closing(Cl()) as c:
    print(type(c).__name__)
with suppress(KeyError, ValueError):
    raise KeyError
with suppress(ValueError):
    raise ExceptionGroup('g', [ValueError(1)])


def h():
    with suppress(ValueError):
        raise ExceptionGroup('g', [ValueError(1), KeyError(2)])


err(h)


def h():
    with suppress(ValueError):
        raise TypeError('t')


err(h)
s = io.StringIO()
with redirect_stdout(s) as t:
    print('to s')
    print(t is s)
with redirect_stderr(s):
    print('err s', file=sys.stderr)
print(repr(s.getvalue()))
with nullcontext(5) as n:
    print(n)
d = os.getcwd()
with chdir('/'):
    print(os.getcwd())
print(os.getcwd() == d)


class E:

    def __init__(self, n, ret=False, exc=None):
        self.n = n
        self.ret = ret
        self.exc = exc

    def __enter__(self):
        print('E in', self.n)
        return self.n

    def __exit__(self, t, v, tb):
        print('E out', self.n, t and t.__name__, v)


with ExitStack() as st:
    print(st.enter_context(E(1)), st.enter_context(E(2)))
    print(st.callback(print, 'cb', 3, sep='-') is print)

    @st.push
    def ex(t, v, tb):
        print('push', t)
        return True
    raise IndexError('ix')
st = ExitStack()
st.enter_context(E(9))
st2 = st.pop_all()
st.close()
print('--')
st2.close()
err(lambda: ExitStack().enter_context(3))


def h():
    with ExitStack() as st:

        @st.push
        def a(*e):
            raise KeyError('inner')
        raise ValueError('outer')


try:
    h()
except KeyError as e:
    print(repr(e), repr(e.__context__))
print(issubclass(E, AbstractContextManager), isinstance(E(1), AbstractContextManager))
print(issubclass(int, AbstractContextManager), issubclass(ExitStack, AbstractAsyncContextManager))


class AC(AbstractContextManager):

    def __exit__(self, *a):
        return None


with AC() as x:
    print(type(x).__name__)
err(lambda: type('Q', (AbstractContextManager,), {})())


class AE:

    def __init__(self, n):
        self.n = n

    async def __aenter__(self):
        print('AE in', self.n)
        return self.n

    async def __aexit__(self, t, v, tb):
        print('AE out', self.n, t and t.__name__)
        return t is ValueError

    async def aclose(self):
        print('aclosed')


@asynccontextmanager
async def acm(a):
    """acm doc"""
    print('a in')
    try:
        yield a
    finally:
        print('a out')


@acm(1)
async def adeco(x):
    return x + 1


class ACD(contextlib.AsyncContextDecorator):

    async def __aenter__(self):
        print('acd in')
        return self

    async def __aexit__(self, *e):
        print('acd out')
        return False


@ACD()
async def adeco2(x):
    return x + 2


async def main():
    async with acm(4) as v:
        print(v)
    print(await adeco(1), await adeco2(1), adeco.__name__)
    async with aclosing(AE(1)) as a:
        print(a.n)
    async with nullcontext(3) as n:
        print(n)
    async with AsyncExitStack() as st:
        print(await st.enter_async_context(AE(1)), st.enter_context(E(2)))

        async def cb(*a, **k):
            print('async cb', a, k)
        st.push_async_callback(cb, 1, k=2)
        st.callback(print, 'sync cb')

        @st.push_async_exit
        async def pae(t, v, tb):
            print('pae', t)
            return False
        raise ValueError('async')
    st = AsyncExitStack()
    await st.enter_async_context(AE(5))
    await st.aclose()
    try:
        await st.enter_async_context(3)
    except TypeError as e:
        print(e)


asyncio.run(main())
print(issubclass(AE, AbstractAsyncContextManager), sorted(contextlib.__all__), acm.__doc__)
print(AbstractContextManager[int], type(suppress().__enter__()))
lock = threading.Lock()
with ExitStack() as st, open(__file__) as f:
    st.enter_context(lock)
    print(lock.locked(), st.enter_context(f) is f, f.closed)
print(lock.locked(), f.closed)
