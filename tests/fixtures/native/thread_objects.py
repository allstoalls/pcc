"""Threads: subclasses, names, daemons, hooks, timers, barriers and program end."""
import threading, sys, time

class Worker(threading.Thread):
    def __init__(self, n, out):
        threading.Thread.__init__(self)
        self.n = n
        self.out = out
    def run(self):
        self.out.append(self.n * self.n)

class Named(threading.Thread):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, name="named", daemon=True, **kwargs)
    def run(self):
        super().run()
        box.append(threading.current_thread().name)

out = []
ws = [Worker(i, out) for i in range(4)]
for w in ws: w.start()
for w in ws: w.join()
print(sorted(out), [w.is_alive() for w in ws])
box = []
t = Named(target=box.append, args=("ran",))
print(t.name, t.daemon, t.ident is None, repr(t))
t.start(); t.join()
print(box, t.ident is not None)
print(isinstance(t, threading.Thread), issubclass(Worker, threading.Thread))
print(threading.current_thread() is threading.main_thread(), threading.main_thread().name)
print(threading.active_count(), [x.name for x in threading.enumerate()])

def bad():
    raise ValueError("boom")
def hook(args):
    print("hook", args.exc_type.__name__, args.exc_value, args.thread.name, len(args))
threading.excepthook = hook
t = threading.Thread(target=bad, name="bad"); t.start(); t.join()
threading.excepthook = threading.__excepthook__
t = threading.Thread(target=sys.exit, args=(3,)); t.start(); t.join()
for call in (lambda: t.start(), lambda: threading.Thread().join(), lambda: threading.current_thread().join(), lambda: setattr(t, "daemon", True)):
    try: call()
    except RuntimeError as e: print("RuntimeError", e)
fired = threading.Event()
tm = threading.Timer(0.01, fired.set); tm.start(); print(fired.wait(5)); tm.join()
tm = threading.Timer(30, fired.set); tm.start(); tm.cancel(); tm.join(); print(tm.finished.is_set())
b = threading.Barrier(3, action=lambda: print("action"))
got = []
def meet(): got.append(b.wait(5))
ts = [threading.Thread(target=meet) for _ in range(3)]
for x in ts: x.start()
for x in ts: x.join()
print(sorted(got), b.parties, b.n_waiting, b.broken)
b2 = threading.Barrier(2)
try: b2.wait(0.01)
except threading.BrokenBarrierError: print("broken", b2.broken)
it = threading.serialize_iterator(iter(range(1000)))
tot = []
def drain(): tot.append(sum(it))
ts = [threading.Thread(target=drain) for _ in range(4)]
for x in ts: x.start()
for x in ts: x.join()
print(sum(tot))
print(threading.Thread(target=bad).name.startswith("Thread-"), threading.Thread(target=bad).name.endswith(" (bad)"))
def late():
    time.sleep(0.2); print("late thread ends")
threading.Thread(target=late).start()
print("main ends")
