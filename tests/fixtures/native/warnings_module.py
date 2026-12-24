"""warnings: filters, actions, formats and stack levels."""
import sys, io, warnings
from warnings import *


def err(fn):
    try:
        print('ok', fn())
    except BaseException as e:
        print(type(e).__name__ + ': ' + str(e))


def names(log):
    return [(type(w.message).__name__, str(w.message), w.lineno, w.module) for w in log]


print(warnings.__all__, warnings.filters)
with catch_warnings(record=True) as log:
    simplefilter('always')
    warn('a')
    warn('b', DeprecationWarning)
    warn(UserWarning('c'))
    warn('d', stacklevel=2)

    def inner():
        warn('in', stacklevel=2)
    inner()
print(names(log))
print(log[0], repr(log[0]), log[0].category, log[0].file, log[0].line, log[0].source)
with catch_warnings(action='error'):
    err(lambda: warn('boom'))
    err(lambda: warn('boom', SyntaxWarning))
with catch_warnings(action='ignore', category=(UserWarning, DeprecationWarning)):
    print(warnings.filters[0])
    warn('silent')
    warn('silent', DeprecationWarning)
    err(lambda: print('n'))
with catch_warnings(record=True) as log:
    simplefilter('ignore', (UserWarning, FutureWarning))
    simplefilter('always', RuntimeWarning, append=True)
    print(warnings.filters[0], warnings.filters[-1])
    warn('x')
    warn('y', FutureWarning)
    warn('z', RuntimeWarning)
print(names(log))
with catch_warnings(record=True) as log:
    resetwarnings()
    print(warnings.filters)
    filterwarnings('ignore', 'Skip .*this')
    filterwarnings('always', module='__ma')
    filterwarnings('error', category=BytesWarning, lineno=4)
    print(warnings.filters)
    warn('skip me this')
    warn('not skipped')
    warn('b', BytesWarning)
print(names(log))
with catch_warnings(record=True) as log:
    simplefilter('default')
    for i in range(3):
        warn('loop')
    simplefilter('module')
    for i in range(3):
        warn('m%d' % (i // 2))
    simplefilter('once')
    warn('once')
    warn('once')
    warn_explicit('once', UserWarning, 'g.py', 4)
    warn_explicit('once', UserWarning, 'h.py', 7)
print(names(log))
for a in (lambda: simplefilter('foo'), lambda: simplefilter('error', lineno=-1), lambda: simplefilter('error', lineno='1'), lambda: filterwarnings('bad'), lambda: filterwarnings('error', 3), lambda: filterwarnings('error', '', int), lambda: filterwarnings('error', '', UserWarning, 5), lambda: filterwarnings('error', lineno=-2), lambda: warn('x', 3), lambda: warn('x', int), lambda: warn('x', skip_file_prefixes=['a']), lambda: warn('x', skip_file_prefixes=('a', 3)), lambda: warn('x', stacklevel='a'), lambda: warn_explicit('x', UserWarning, 'f.py', '3'), lambda: warn_explicit('x', UserWarning, 'f.py', 3, registry=[]), lambda: warn_explicit('x', UserWarning, None, 3), lambda: warn_explicit('x', UserWarning, 'f.py', 3, module_globals=3)):
    err(a)
out = io.StringIO()
old = sys.stderr
sys.stderr = out
warn('to stderr')
warn_explicit('explicit', DeprecationWarning, 'nofile.py', 12)
warn_explicit('explicit', UserWarning, 'nofile.py', 12, module='mod', registry={})
showwarning('shown', UserWarning, 'x.py', 3, line='the line')
showwarning('shown', UserWarning, 'x.py', 3, out)
sys.stderr = old
print(out.getvalue().replace(__file__, 'FILE'))
print(formatwarning('msg', UserWarning, 'x.py', 5), end='')
print(formatwarning(UserWarning('msg'), UserWarning, 'x.py', 5, '  src line '), end='')
print(formatwarning('msg', UserWarning, __file__, 2).replace(__file__, 'FILE'), end='')


def show(message, category, filename, lineno, file=None, line=None):
    print('custom', message, category.__name__)
    print(lineno)


with catch_warnings():
    warnings.showwarning = show
    simplefilter('always')
    warn('hooked')
print(warnings.showwarning is showwarning)
with catch_warnings():
    warnings.formatwarning = lambda m, c, f, l, line=None: 'FMT %s %s\n' % (m, l)
    simplefilter('always')
    sys.stderr = out = io.StringIO()
    warn('fmt')
    sys.stderr = old
    print(out.getvalue(), end='')
    warnings.formatwarning = formatwarning
c = catch_warnings(record=True)
print(repr(c), repr(catch_warnings()))
c.__enter__()
err(c.__enter__)
c.__exit__(None, None, None)
err(lambda: catch_warnings().__exit__())


@deprecated('use g')
def f(x):
    """doc"""
    return x + 1


@deprecated('use D', category=FutureWarning, stacklevel=1)
class C:

    def __init__(self, a=0):
        self.a = a


class C2:

    def __init_subclass__(cls, **k):
        print('sub', cls.__name__, k)


C2 = deprecated('no C2')(C2)


@deprecated('silent', category=None)
def quiet():
    return 5


@deprecated('empty')
class Plain:
    pass


with catch_warnings(record=True) as log:
    simplefilter('always')
    print(f(1), f.__name__, f.__doc__, f.__deprecated__, C(4).a, C.__deprecated__)
    print(quiet(), quiet.__deprecated__)

    class D(C):
        pass

    class E(C2, k=1):
        pass
    print(D(2).a, type(E()).__name__)
    Plain()
    err(lambda: Plain(3))
print(names(log))
err(lambda: deprecated('x')(5))
r = {}
with catch_warnings():
    simplefilter('module')
    sys.stderr = io.StringIO()
    warn_explicit('m1', UserWarning, 'f.py', 3, 'mod', r)
    warn_explicit('m1', UserWarning, 'f.py', 4, 'mod', r)
    sys.stderr = old
print(sorted(map(str, r.items()))[:-1])
err(lambda: warnings._deprecated('thing', remove=(3, 20)))
err(lambda: warnings._deprecated('thing', remove=(3, 9)))


class Sub(UserWarning):
    pass


with catch_warnings(record=True) as log:
    filterwarnings('error', category=Sub)
    filterwarnings('ignore', category=UserWarning, append=True)
    err(lambda: warn('s', Sub))
    warn('u')
print(names(log), len(warnings.filters), warnings.defaultaction, warnings.onceregistry == {})
import warnings


def err(fn):
    try:
        print('ok', fn())
    except BaseException as e:
        print(type(e).__name__ + ': ' + str(e))


W = warnings
err(lambda: W.warn('x', 3))
err(lambda: W.warn('x', int))
err(lambda: W.warn('x', skip_file_prefixes=['a']))
err(lambda: W.warn('x', skip_file_prefixes=('a', 3)))
err(lambda: W.warn('x', stacklevel='a'))
with W.catch_warnings(record=True) as log:
    W.simplefilter('always')
    err(lambda: W.warn('x', stacklevel=0))
    err(lambda: W.warn('x', stacklevel=-4))
    err(lambda: W.warn('x', stacklevel=100))
    for w in log:
        print(w.filename.rpartition('/')[2], w.lineno, w.module)
err(lambda: W.warn_explicit('x', int, 'f.py', 3))
err(lambda: W.warn_explicit('x', UserWarning, 'f.py', '3'))
err(lambda: W.warn_explicit('x', UserWarning, 'f.py', 3, registry=[]))
err(lambda: W.warn_explicit('x', UserWarning, None, 3))
err(lambda: W.warn_explicit('x', UserWarning, 'f.py', 3, module_globals=3))
err(lambda: W.warn_explicit(3, UserWarning, 'f.py', 3))
r = {}
W.warn_explicit('m1', UserWarning, 'f.py', 3, 'mod', r)
print(r)
with W.catch_warnings(record=True) as log:
    W.simplefilter('once')
    r = {}
    W.warn_explicit('m1', UserWarning, 'f.py', 3, 'mod', r)
    W.warn_explicit('m1', UserWarning, 'f.py', 4, 'mod', r)
    W.warn_explicit('m1', UserWarning, 'g.py', 4, 'mod2', {})
    W.warn_explicit('m1', UserWarning, 'g.py', 5)
    W.warn_explicit('m1', UserWarning, 'g.py', 6)
    print(r, len(log), W.onceregistry)
with W.catch_warnings(record=True) as log:
    W.simplefilter('module')
    r = {}
    W.warn_explicit('m1', UserWarning, 'f.py', 3, 'mod', r)
    W.warn_explicit('m1', UserWarning, 'f.py', 4, 'mod', r)
    print(r, len(log))
for f in (['bad'], [('default', None, UserWarning, None)], [(3, None, UserWarning, None, 0)], [('foo', None, UserWarning, None, 0)], [('ignore', None, UserWarning, None, 'x')], 5, [('ignore', 5, UserWarning, None, 0)], [['ignore', None, UserWarning, None, 0]], [('ignore', 'x', UserWarning, None, 0)], [('ignore', 'x', UserWarning, 'f', 0)]):
    with W.catch_warnings():
        W.filters = f
        print(f)
        err(lambda: W.warn_explicit('x', UserWarning, 'f.py', 3, 'f'))
with W.catch_warnings():
    W.resetwarnings()
    W.defaultaction = 'error'
    err(lambda: W.warn_explicit('x', UserWarning, 'f.py', 3))
    W.defaultaction = 3
    err(lambda: W.warn_explicit('x', UserWarning, 'f.py', 3))
    del W.defaultaction
    err(lambda: W.warn_explicit('x', UserWarning, 'f.py', 3))
    W.defaultaction = 'default'


class T(UserWarning):

    def __str__(self):
        return 't'


with W.catch_warnings(record=True) as log:
    W.simplefilter('always')
    W.warn(T('a'), DeprecationWarning, source=4)
    print(log[0], repr(log[0]))
    print(log[0].source)
    err(lambda: W.warn_explicit('x', UserWarning, 'f.py', 3, None, None, {'__name__': 'f', '__loader__': 3}))
    err(lambda: W.warn(None))
    err(lambda: W.warn(5))
    print([(x.message, x.category) for x in log])
W.showwarning = 5
err(lambda: W.warn('zz'))
with catch_warnings(record=True) as shown:
    simplefilter('always')
    warn_explicit('first', UserWarning, 'probe.py', 7)
    filterwarnings('ignore', message='skip')
    warn_explicit('skip this', UserWarning, 'probe.py', 8)
print([(str(w.message), w.filename, w.lineno) for w in shown])
