import atexit
import sys
import threading


def say(*words, end="!"):
    print("exit", *words, end + "\n", end="", flush=True)


def boom():
    print("boom runs", flush=True)
    raise ValueError("from an exit function")


class Callable:
    def __call__(self, value):
        print("object called", value, flush=True)


released = threading.Event()


def worker():
    # The main thread has ended by now; the exit functions wait for this one.
    released.wait()
    print("thread done", flush=True)


print(atexit.register(say, "first") is say, atexit._ncallbacks())
atexit.register(say, "second", "word", end="?")
atexit.register(boom)
atexit.register(Callable(), 7)
decorated = atexit.register(lambda: print("lambda ran", flush=True))
atexit.register(say, "removed")
atexit.register(say, "removed again")
print(atexit._ncallbacks())
atexit.unregister(say)
print(atexit._ncallbacks())
atexit.register(say, "last registered")
try:
    atexit.register(3)
except TypeError as error:
    print("TypeError", error)
threading.Thread(target=worker).start()
print("main ends", flush=True)
released.set()
sys.exit(3)
