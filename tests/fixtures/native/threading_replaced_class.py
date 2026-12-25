"""threading.Event() after the program puts another class there."""
import threading
class Fake:
    def __init__(self, *args): self.args = args
    def set(self): print("fake set", self.args)
real = threading.Event
threading.Event = Fake
def make():
    return threading.Event()
make().set()
threading.Event = real
e = make(); e.set(); print(e.is_set(), type(e))
s = threading.Semaphore(2); print(s.acquire(), s.acquire(), s.acquire(blocking=False))
try: threading.Semaphore(-1)
except ValueError as x: print(x)
try: threading.Event(1)
except TypeError as x: print("TypeError")
c = threading.Condition()
with c: print(c.notify())
print(type(threading.Lock()).__name__, type(threading.RLock()).__name__, type(c), type(s))
