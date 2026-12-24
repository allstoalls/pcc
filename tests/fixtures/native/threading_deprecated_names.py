"""The old names of an event's and a condition's methods."""
import threading
import warnings

warnings.simplefilter("ignore")
event, condition = threading.Event(), threading.Condition()
print(event.isSet(), event.set(), event.isSet())
with condition:
    print(condition.notifyAll())
