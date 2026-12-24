# A class of threading is the same value however a module gets at it.
import threading_names_source
from threading_names_source import Event as E2
import threading
def show(f):
    try: print(f())
    except Exception as e: print(type(e).__name__, e)
show(lambda: threading_names_source.Event is threading.Event)
show(lambda: E2 is threading.Event)
show(lambda: "Event" in vars(threading_names_source))
show(lambda: type(threading_names_source.make()) is threading.Event)
show(lambda: threading_names_source.Lock is threading.Lock)
show(lambda: threading_names_source.ident is threading.get_ident)
def inner():
    from threading import Condition, Semaphore as S
    return Condition, S, S(2)
show(lambda: inner()[0] is threading.Condition)
show(lambda: type(inner()[2]) is inner()[1])
