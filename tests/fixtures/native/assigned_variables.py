"""Every way to assign a variable of another module by its name."""
import threading

import assigned_settings as settings
from assigned_settings import label as early_label, limit as early


class New:
    name = "new"
    limit = 1

    def shown(self):
        return "New.shown"


def configure(on):
    settings.flag = on
    settings.limit = 10
    settings.rate = 2
    settings.DEBUG = "yes"
    settings.count = 41
    settings.label = "new label"
    settings.handler = lambda x: x * 2
    settings.pair = [3]
    settings.late = None
    settings.table["z"] = 0


def by_parameter(settings):
    settings.limit = 99
    settings.limit += 1
    return settings.limit


def by_local():
    settings = New()
    settings.count = 5
    setattr(settings, "count", 6)
    return settings.count


def by_local_import():
    import assigned_settings
    assigned_settings.count = 5
    setattr(assigned_settings, "flag", "local")
    assigned_settings.limit += 1
    return assigned_settings.show()


def quiet(args):
    print("quiet", args.exc_type.__name__, args.thread.name)


def boom():
    raise KeyError("k")


def run_quietly():
    import threading
    saved, threading.excepthook = threading.excepthook, quiet
    thread = threading.Thread(target=boom, name="first")
    thread.start()
    thread.join()
    threading.excepthook = saved
    print(threading.excepthook is threading.__excepthook__)


print(settings.show(), settings.call(), settings.bump())
configure(True)
print(settings.show(), settings.call(), settings.bump(), settings.count)
settings.db = New()
print(settings.show()[0], settings.shown(), settings.limit, early, early_label, settings.label)
settings.count += 5
settings.table |= {"q": 1}
settings.pair += [4]
settings.limit -= 1
setattr(settings, "flag", 3)
print(settings.show(), settings.bump())
print(by_parameter(New()), by_local(), settings.limit, settings.count)
print(by_local_import())
for settings.limit in range(3):
    print(settings.show()[3])
(settings.rate, settings.label), settings.count = (4.5, "t"), 8
print(settings.show())
settings.db = None
settings.limit = "x"
try:
    settings.show()
except TypeError as error:
    print(error)
settings.added = 7
print(settings.added, settings.bump())
run_quietly()
threading.excepthook = quiet
last = threading.Thread(target=boom, name="second")
last.start()
last.join()
