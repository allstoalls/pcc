class Uses:
    def make(self):
        lock = RLock()
        with lock:
            return type(lock).__name__


def now():
    return sqrt(4), partial(int, "5")(), dumps([1])


from math import sqrt
from functools import partial
from threading import RLock, current_thread
from json import dumps
print(Uses().make(), now(), current_thread().name)
