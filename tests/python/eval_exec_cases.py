"""Sources for ``eval`` and ``exec``, and a description of what each does.

test_native_eval_exec.py runs every source with CPython and with pcc's
interpreter and compares the descriptions. This file is also the first part of
the program that pcc compiles for that, so it uses only what a native program
has.
"""
EVAL = [
    '1 + 2 * 3',
    '2 ** -1',
    '7 // 2, 7 % 3, 7 / 2',
    '-x ** 2',
    '~x',
    'not x',
    'x if y else z',
    'x < y < 10',
    'x < y > 100',
    'x == 3 and y or z',
    'a[0]',
    'a[1:]',
    'a[::-1]',
    'a[-1]',
    "d['k']",
    "d.get('nope', 5)",
    'len(a) + sum(a)',
    "'%s-%d' % ('a', 3)",
    "'a' 'b' r'\\n' '\\n'",
    "b'\\x00a' b'\\'b'",
    "f'{x}'",
    "f'{x:>5}|{x!r:<4}|{{}}'",
    "f'{x=}'",
    "f'{x:{w}}'",
    "f'{x:>{w}.{p}f}'",
    'f\'{d["k"]}\'',
    "f'a{x}b' 'c'",
    "'\\u00e9\\N{BULLET}'",
    '0x1F, 0o17, 0b11, 1_000, 1e3, .5, 3j, 00',
    '[i * i for i in range(5) if i % 2]',
    '{i: str(i) for i in range(3)}',
    '{i % 2 for i in range(5)}',
    'list(i for i in a)',
    '[(i, j) for i in range(3) for j in range(i)]',
    '[i for i in a if i > 1 if i < 3]',
    '[[j for j in range(i)] for i in range(3)]',
    '(lambda q: q + x)(1)',
    '(lambda *q, **k: (q, sorted(k.items())))(1, 2, z=3)',
    '(lambda a, b=2, /, c=3, *, d=4: (a, b, c, d))(1, c=9)',
    'sorted(a, key=lambda v: -v)',
    'max([1, 5, 3])',
    '(t := 5) + t',
    '[t := i for i in range(3)]',
    'any((hit := i) > 1 for i in range(5)) and hit',
    '[*a, 0]',
    '(*a, *a)',
    '{*a}',
    "{**d, 'z': 1}",
    'dict(**d, q=2)',
    'max(*a)',
    "print(*a, sep='-')",
    '()',
    '(1,)',
    '1,',
    '1, 2',
    '[]',
    '{}',
    '{1}',
    '{1: 2}',
    '...',
    'None',
    'True and False',
    'None is None',
    '1 is not None',
    '3 in a, 9 not in a',
    'x.bit_length()',
    "'a,b'.split(',')",
    "'{}'.format(x)",
    'isinstance(x, int)',
    'type(x).__name__',
    'str(1.5)',
    "int('7')",
    "repr('q')",
    'chr(65) + chr(0x20ac)',
    '(1 if x else 2)',
    'x or y',
    "0 or ''",
    '0 and 1',
    "[] or 'e'",
    '1 < 2 < 3 < 4',
    '1 < 2 and 3 < 4 > 1',
    'a == [1, 2, 3]',
    'divmod(7, 2)',
    'slice(1, 2)',
    '1 if 0 else 2 if 0 else 3',
    '  x',
    '\tx',
    'x\n',
    'x # c',
    '(x\n + y)',
    "{'a': [1, {'b': 2}]}['a'][1]['b']",
    "eval('x + 1')",
    "eval('x + q', {'x': 1, 'q': 2})",
    'sorted(locals()) == sorted(globals())',
    'a[0:2] + [x]',
    '-1 ** 2',
    "'x' * 3",
    '1 + 1.5',
    '1 << 4 | 3 ^ 1 & 7',
    '5 - -3',
    '+x',
    'not not x',
    'lambda: 0 and 1',
    '(lambda: (yield))',
    '__name__',
    '__debug__',
    'nope',
    '1 / 0',
    "d['nope']",
    'a[10]',
    'x.nope',
    'None.x',
    "1 + 'a'",
    'len()',
    'len(5)',
    '(lambda a: a)()',
    '(lambda a, b=1: a)(1, 2, 3)',
    '(lambda a: a)(b=1)',
    '(lambda a: a)(1, a=1)',
    '(lambda a, b, c: a)()',
    '(lambda a, b: a)()',
    '(lambda *, k: k)()',
    '(lambda *, k: k)(1)',
    '(lambda a, *, k=1: k)(1, 2, k=3)',
    '(lambda a, /: a)(a=1)',
    'max(*5)',
    'dict(**5)',
    'dict(**{1: 2})',
    '[*5]',
    '{**5}',
    'x()',
    "int('z')",
    '(lambda: q)()',
    "f'{x:z}'",
    "f'{nope}'",
    "'a' < 1",
    "-'a'",
    "a['x']",
    '{[]: 1}',
    '{[]}',
    'iter(5)',
    '[i for i in 5]',
    '(i for i in 5)',
    "dict(q=1, **{'q': 2})",
    '',
    '1 +',
    'a b',
    'a = 1',
    'x;',
    '1\n2',
    '(1',
    '1)',
    '(1]',
    "'a",
    'x := 1',
    '*a',
    'def f(): pass',
    'f(a=1, 2)',
    'f(**d, 1)',
    'f(**d, *a)',
    'f(a=1, a=2)',
    '0777',
    'await x',
    'yield',
    'lambda a, a: 1',
    'lambda a=1, b: 1',
    'if',
    '1 if 2',
    '[1, 2',
    '{1: 2, 3}',
    'x.',
    '@',
    '$',
    'x !',
    "'''a",
]

EXEC = [
    'r = 1',
    'r = s = 5',
    'p, q = 1, 2',
    'p, (q, r) = 1, (2, 3)',
    'p, *q = range(4)',
    '*p, q = range(4)',
    "[p, q] = 'ab'",
    'r = 1; s = 2',
    'r = []\nr.append(1)\nr += [2]',
    'r = 5\nr -= 1\nr *= 3\nr //= 2\nr **= 2\nr %= 7\nr <<= 3\nr |= 1\nr ^= 2\nr &= 11\nr >>= 1',
    "r = {}\nr['a'] = 1\nr['a'] += 1\ndel r['a']\nr['b'] = 2",
    "if x:\n  r = 'yes'\nelif y:\n  r = 'no'\nelse:\n  r = 'else'",
    'r = 0\nfor i in range(5):\n  if i == 3: break\n  if i == 1: continue\n  r += i\nelse:\n  r = -1',
    'r = 0\nfor i in range(3): r += i\nelse: r += 100',
    "r = 0\nwhile True:\n  r += 1\n  if r > 5: break\nelse:\n  r = 'never'",
    "r = 3\nwhile r: r -= 1\nelse: r = 'done'",
    "def f(a, b=2, *c, k=3, **kw):\n  'doc'\n  return a, b, c, k, sorted(kw.items())\nr = f(1), f(1, 2, 3, k=4, z=5), f.__name__, f.__doc__",
    'def f():\n  return x\nr = f()',
    'def fact(n):\n  return 1 if n < 2 else n * fact(n - 1)\nr = fact(10)',
    'def outer():\n  n = 0\n  def inc():\n    nonlocal n\n    n += 1\n    return n\n  return inc\nc = outer()\nr = [c(), c(), c()]',
    'def f():\n  global g\n  g = 7\nf()\nr = g',
    'def f():\n  def g(): return v\n  v = 4\n  return g()\nr = f()',
    'fs = [lambda: i for i in range(3)]\nr = [f() for f in fs]',
    "def deco(f):\n  return lambda *a: ('d', f(*a))\n@deco\ndef f(a): return a\nr = f(2)",
    'def f(a=[]):\n  a.append(1)\n  return a\nf(); r = f()',
    'def f(): pass\nr = f()',
    'def f():\n  for i in range(3):\n    if i == 1: return i\nr = f()',
    'try:\n  1 / 0\nexcept ZeroDivisionError as e:\n  r = str(e)',
    "try:\n  [][1]\nexcept (KeyError, IndexError) as e:\n  r = type(e).__name__\nfinally:\n  s = 'fin'",
    'try:\n  r = 1\nexcept Exception:\n  r = 2\nelse:\n  r = 3\nfinally:\n  s = 4',
    "try:\n  try:\n    raise ValueError('v')\n  except KeyError: pass\nexcept ValueError as e:\n  r = e.args",
    "try:\n  try:\n    raise ValueError('v')\n  except ValueError:\n    raise\nexcept ValueError as e:\n  r = repr(e)",
    "def f():\n  try:\n    return 1\n  finally:\n    L.append('f')\nL = []\nr = f()",
    "def f():\n  try:\n    raise KeyError(1)\n  finally:\n    L.append('f')\nL = []\ntry: f()\nexcept KeyError: r = L",
    "try:\n  raise ValueError('a') from KeyError('b')\nexcept ValueError as e:\n  r = repr(e.__cause__)",
    'for i in range(3):\n  try:\n    continue\n  finally:\n    r = i',
    'try:\n  pass\nexcept 5:\n  pass',
    'try:\n  1/0\nexcept 5:\n  pass',
    "raise ValueError('boom')",
    'raise',
    'raise ValueError',
    'raise 5',
    'assert x == 3',
    'assert x == 4',
    "assert x == 4, 'msg %d' % x",
    'class C:\n  k = 1\n  def m(self, a): return self.k + a\nr = C().m(2), C.__name__, C.k',
    "class C:\n  def __init__(self, v): self.v = v\n  def __repr__(self): return 'C(%r)' % self.v\n  def __eq__(self, o): return self.v == o.v\n  __hash__ = None\nr = repr([C(1), C('a')]), C(1) == C(1), C(1) == C(2)",
    "class A:\n  def hi(self): return 'A'\nclass B(A):\n  def hi(self): return 'B' + super().hi()\nr = B().hi(), isinstance(B(), A)",
    'class A:\n  def __init__(self, n): self.n = n\nclass B(A):\n  def __init__(self): super().__init__(9)\nr = B().n',
    'class C:\n  @property\n  def p(self): return 5\n  @staticmethod\n  def s(a): return a\n  @classmethod\n  def c(cls): return cls.__name__\nr = C().p, C.s(1), C.c()',
    "class C:\n  __x = 1\n  def g(self): return self.__x\nr = C().g(), hasattr(C, '_C__x'), hasattr(C, '__x')",
    "class C(Exception): pass\ntry: raise C('q')\nexcept C as e: r = e.args",
    'class C:\n  a = 1\n  b = a + 1\n  l = [q for q in (a, b)]\nr = C.l',
    'class C:\n  a = 1\n  b = [a for _ in (1,)]',
    'def f():\n  class D:\n    def m(self): return 1\n  return D.__qualname__, D.m.__qualname__\nr = f()',
    "with CM('a') as v:\n  r = v\nlog = LOG[:]",
    "with CM('a') as v, CM('b') as w:\n  r = v + w\nlog = LOG[:]",
    "box = CM('a')\nwith (CM('b')) as box.name:\n  r = box.name\ndel box\nlog = LOG[:]",
    "with CM('s'):\n  raise KeyError(1)\nr = 'suppressed'",
    "def f():\n  with CM('a') as v: return v\nr = f()",
    "with CM('a'):\n  raise ValueError(1)",
    'import math\nr = math.sqrt(16)',
    "import os.path\nr = os.path.basename('a/b')",
    "import os.path as p\nr = p.basename('a/b')",
    'from math import floor, ceil as c\nr = floor(1.5), c(1.5)',
    'from operator import nope_nope',
    'import nope_nope',
    'from functools import reduce\nr = reduce(lambda a, b: a + b, [1, 2, 3])',
    'del x',
    'del nope',
    'r = [1, 2, 3]\ndel r[0], r[0]',
    'x: int',
    'r: int = 5',
    'pass',
    '',
    '\n\n# c\n',
    'r = 1\n\n\ns = 2\n',
    'if 1:\n\n  # c\n  r = 1\n\n  s = 2\n',
    'r = (1,\n 2)',
    'r = 1 \\\n + 2',
    "exec('r = 9')",
    "exec('s = r', {'r': 5}, globals())",
    "r = eval('x * 2')",
    'r = [y for y in range(3)]\ns = y',
    'r = (lambda: x)()',
    "def f():\n  a = 1\n  return eval('a + x')\nr = f()",
    "def f():\n  a = 1\n  exec('a = 2')\n  return a\nr = f()",
    'def f(a, b):\n  c = 3\n  return sorted(locals().items())\nr = f(1, 2)',
    "r = 'in' if 'x' in globals() else 'out'",
    'r = dir()',
    'i = 0\nr = []\nwhile i < 3:\n  i += 1\n  if i == 2: continue\n  r.append(i)',
    "r = {k: v for k, v in zip('ab', (1, 2))}",
    'r = sum(i for i in range(10) if i % 2)',
    'x = x + 1',
    'r = open',
    'p, q = 1',
    'p, q = 1, 2, 3',
    'p, q = 1,',
    'p, *q, r = (1,)',
    'p, q = iter((1, 2, 3))',
    'def f():\n  v\n  v = 1\nf()',
    'def f():\n  def g(): return v\n  g()\n  v = 1\nf()',
    'def f():\n  del v\n  v = 1\nf()',
    'nope += 1',
    'for i in 5: pass',
    'with 5: pass',
    'def f(a): pass\nf()',
    'def f(a): pass\nf(1, 2)',
    'class C:\n  def m(self): pass\nC().m(1)',
    'x.y = 1',
    'x[0] = 1',
    'd.a.b = 1',
    'def f(): return f()\nf()',
    'return 1',
    'break',
    'continue',
    'if 1: break',
    'def f(): break',
    'while 1:\n  def g(): break',
    '1 = 2',
    'f() = 1',
    'x + 1 = 2',
    '(x, 1) = 2',
    'None = 1',
    'True = 1',
    'del 1',
    'del f()',
    'for 1 in x: pass',
    'x < 1 = 2',
    "'a' = 1",
    '[x for x in a] = 1',
    '*p = 1',
    '*p, *q = 1',
    'nonlocal x',
    'def f():\n  nonlocal q',
    'def f(x):\n  global x',
    'def f():\n  print(x)\n  global x',
    'def f():\n  x = 1\n  global x',
    'def f(a, a): pass',
    'def f(a=1, b): pass',
    'def f():\n  from math import *',
    '  x = 1',
    'if 1:\nx = 1',
    'def f():\n  x\n y',
    'x = (1',
    "x = 'a",
    'x ++ 1 1',
    'try:\n  pass\nexcept:\n  pass\nexcept ValueError:\n  pass',
    'class C:\n  return 1',
    'yield 1',
    'x = yield',
    'def f(:\n pass',
    'x +',
    'def f()\n  pass',
    'else: pass',
    'import',
    'from x',
    'x = 5 5',
    'class',
    'a.1',
]


class CM:
    def __init__(self, name):
        self.name = name

    def __enter__(self):
        LOG.append("in " + self.name)
        return self.name

    def __exit__(self, kind, value, traceback):
        LOG.append("out " + self.name + (" " + kind.__name__ if kind else ""))
        return kind is KeyError


LOG = []
# pcc's interpreter drops annotations, so it makes no annotation names.
UNSHOWN = ("__builtins__", "CM", "LOG", "__annotate__", "__conditional_annotations__")


def names():
    """Fresh globals for one source."""
    del LOG[:]
    return {"x": 3, "y": 5, "z": 7, "a": [1, 2, 3], "d": {"k": "v"}, "w": 6, "p": 2,
            "CM": CM, "LOG": LOG}


def show(value):
    """``value`` as text without addresses and file names."""
    if callable(value):
        return "<" + type(value).__name__ + " " + getattr(value, "__name__", "?") + ">"
    if type(value).__name__ in ("generator", "module"):
        return "<" + type(value).__name__ + ">"
    if isinstance(value, dict):
        return "{" + ", ".join([show(key) + ": " + show(value[key]) for key in value]) + "}"
    if isinstance(value, list):
        return "[" + ", ".join([show(item) for item in value]) + "]"
    return repr(value)


def outcome(call, source, local_names):
    """The result or exception of ``call(source, ...)`` and the names it
    changed, as one line of text."""
    global_names = names()
    try:
        if local_names is None:
            result = call(source, global_names)
        else:
            result = call(source, global_names, local_names)
    except Exception as error:
        text = type(error).__name__ + ": " + str(error)
    else:
        text = show(result)
    before = names()
    parts = []
    for key in sorted(global_names):
        if key in UNSHOWN:
            continue
        if key in before and before[key] == global_names[key]:
            continue
        parts.append(key + "=" + show(global_names[key]))
    for key in before:
        if key not in global_names:
            parts.append("-" + key)
    if local_names is not None:
        for key in sorted(local_names):
            if key not in UNSHOWN:
                parts.append("local " + key + "=" + show(local_names[key]))
    return text + (" | " + ", ".join(parts) if parts else "")


def locals_for(separate):
    """The ``locals`` argument: none, or a mapping of its own."""
    return {"only": 1, "x": 30} if separate else None
