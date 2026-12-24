"""The old names of an event's and a condition's methods."""
import threading
import warnings

warnings.simplefilter("ignore")
event, condition = threading.Event(), threading.Condition()
print(event.isSet(), event.set(), event.isSet())
with condition:
    print(condition.notifyAll())


def wait():
    with condition:
        ready.release()
        print(condition.wait(10))


ready = threading.Semaphore(0)
workers = [threading.Thread(target=wait) for _ in range(2)]
for worker in workers:
    worker.start()
    ready.acquire()
with condition:
    condition.notifyAll()
for worker in workers:
    worker.join()
