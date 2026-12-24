# _threading_local, the version of threading.local in Python.
import threading, _threading_local

store = _threading_local.local(); store.number = 42; print(store.number, store.__dict__)
log = []


def work():
    log.append(sorted(store.__dict__.items())); store.number = 11; log.append(store.number)


thread = threading.Thread(target=work); thread.start(); thread.join(); print(log, store.number)


class Mine(_threading_local.local):
    number = 2

    def __init__(self, /, **values):
        self.__dict__.update(values)

    def squared(self):
        return self.number ** 2


mine = Mine(color="red"); print(mine.number, mine.color); del mine.color; print(mine.squared()); mine.number = 5


def other():
    print(mine.color, mine.squared(), hasattr(mine, "nope"))


thread = threading.Thread(target=other); thread.start(); thread.join(); print(mine.number, hasattr(mine, "color"))
for call in (lambda: _threading_local.local(1), lambda: setattr(store, "__dict__", {}), lambda: delattr(store, "__dict__")):
    try:
        call()
    except (TypeError, AttributeError) as error:
        print(type(error).__name__, error)
