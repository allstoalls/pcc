"""threading.local: attributes, subclasses, slots and lifetimes."""
import threading, gc, weakref

class Plain(threading.local):
    kind = "class"
    def shout(self):
        return self.word.upper()

class Counted(threading.local):
    made = []
    def __init__(self, start, *, step=1):
        self.value = start
        self.step = step
        Counted.made.append(start)
    @property
    def double(self):
        return self.value * 2

class Slotted(threading.local):
    __slots__ = ("shared",)

def run(f):
    out = []
    t = threading.Thread(target=lambda: out.append(f()))
    t.start(); t.join()
    return out[0]

base = threading.local()
base.x = 1
print(base.x, hasattr(base, "y"), run(lambda: hasattr(base, "x")), base.__dict__)
def other():
    base.x = 2
    base.only = "here"
    return base.x, sorted(base.__dict__)
print(run(other), base.x, sorted(base.__dict__))
try:
    base.missing
except AttributeError as e:
    print("AttributeError", e)
del base.x
try:
    del base.x
except AttributeError as e:
    print("AttributeError", e)
p = Plain()
print(p.kind); p.kind = "mine"; p.word = "hi"
print(p.kind, run(lambda: p.kind), p.shout())
c = Counted(5, step=3)
print(c.value, c.step, c.double)
c.value = 7
print(c.double, run(lambda: (c.value, c.step, c.double)), c.value, Counted.made)
s = Slotted()
s.shared = "all"; s.own = 1
print(run(lambda: (s.shared, hasattr(s, "own"))), s.own)
for call in (lambda: threading.local(1), lambda: setattr(base, "__dict__", {})):
    try: call()
    except (TypeError, AttributeError) as e: print(type(e).__name__, e)
print(getattr(base, "nope", "default"), isinstance(p, threading.local), type(p).__name__)

class Obj: pass
kept = []
def leave():
    o = Obj(); kept.append(weakref.ref(o)); base.o = o
run(leave); gc.collect(); print("freed at thread end", kept[0]() is None)
def drop():
    l = threading.local(); o = Obj(); kept.append(weakref.ref(o)); l.o = o
drop(); gc.collect(); print("freed with local", kept[1]() is None)
