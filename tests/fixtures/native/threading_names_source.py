# The names of threading that another module imports from here.
from threading import Event, Lock, get_ident as ident


def make():
    return Event()
