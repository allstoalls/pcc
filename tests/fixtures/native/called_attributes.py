"""Calls of what a property returns, and the ``__call__`` of a class."""
class A:
    @property
    def fn(self): return lambda *a: ("called", a)
    @property
    def text(self): return "text"
class G(A):
    def __getattr__(self, name): return "g " + name
def show(call):
    try: print(call())
    except Exception as e: print(type(e).__name__, e)
a = A(); g = G()
show(lambda: A().fn()); show(lambda: a.fn(1)); show(lambda: A().text()); show(lambda: a.text())
show(lambda: G().fn()); show(lambda: g.fn(1)); show(lambda: G().text()); show(lambda: g.text())
def m():
    x = A(); y = G()
    show(lambda: x.text()); show(lambda: y.text())
    try: x.text()
    except TypeError as e: print(e)
    try: y.text()
    except TypeError as e: print(e)
    print(x.fn(2), y.fn(3))
m()
class S(G):
    def r(self):
        try: self.text()
        except TypeError as e: print(e)
        try: super().text()
        except TypeError as e: print(e)
        return self.fn(1), super().fn(2)
print(S().r())


class P:
    @property
    def fn(self): return lambda *a: ("called", a)
    @property
    def text(self): return "text"
    @classmethod
    def cm(cls): return cls.__name__
class R(P):
    def r(self):
        print(super().text)
        x = super()
        print(x.text, x.fn(5), x.cm())
        print(super().fn(4))
        print(super().cm())
        try: super().text()
        except TypeError as e: print(e)
R().r()


class Empty: pass
class M(classmethod): pass
class D(dict): pass
class Q(property): pass
class St(staticmethod): pass
class I(int): pass
for c in (Empty, M, D, Q, St, I, classmethod, property, dict, int, staticmethod):
    print(c.__name__, hasattr(c, "__call__"), callable(c))
    try: print(type(c.__call__).__name__)
    except Exception as e: print(e)
class Made:
    def __init__(self, x=0): self.x = x
    def __call__(self): return "called", self.x
print(Made.__call__(Made(3)), Empty.__call__().__class__.__name__, dict.__call__(a=1), int.__call__("12"))
