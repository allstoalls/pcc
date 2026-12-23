import copy, threading
from collections import deque

class Loud:
    def __init__(self, owner, name):
        self.owner, self.name = owner, name
    def __del__(self):
        self.owner.append(self.name)

d = deque([1, 2, 3], maxlen=3)
d.append(4); d.appendleft(0); print(d, len(d), d[0], d[-1], d.maxlen)
d[1] = 9; del d[0]; print(d, list(reversed(d)), d.index(3), 9 in d, d.count(9))
d = deque(range(6)); d.rotate(2); d.insert(2, "x"); d.remove("x"); d.reverse(); print(d, d.pop(), d.popleft())
print(copy.copy(d) == d, d + deque([7]), deque([1]) * 3, bool(deque()))
for bad in (lambda: deque().pop(), lambda: d[99], lambda: d["a"], lambda: [d.append(1) for _ in d]):
    try:
        bad()
    except Exception as error:
        print(type(error).__name__, error)
log = []
loud = deque([Loud(log, "a"), Loud(log, "b"), Loud(log, "c")], maxlen=3)
loud.append(1); loud[0] = 2; del loud[1]; loud.clear(); print(log)
again = deque()
again.append(Loud(again, "again")); again.clear(); print(again)

shared, taken, lock = deque(), [], threading.Lock()
def put(first):
    for number in range(first, first + 5000):
        shared.append(number)
def take():
    mine = []
    while len(mine) < 5000:
        try:
            mine.append(shared.popleft())
        except IndexError:
            pass
    with lock:
        taken.extend(mine)
threads = [threading.Thread(target=put, args=(k * 5000,)) for k in range(4)] + [threading.Thread(target=take) for _ in range(4)]
for t in threads: t.start()
for t in threads: t.join()
print(len(taken), sorted(taken) == list(range(20000)), len(shared))
