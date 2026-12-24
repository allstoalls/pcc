"""Every selector class of the platform on pipes."""
import os
import selectors
import threading
import time


class End:
    def __init__(self, descriptor):
        self.descriptor = descriptor

    def fileno(self):
        return self.descriptor


def events(found):
    return [(key.data, mask) for key, mask in found]


print(selectors.DefaultSelector.__name__, selectors.DefaultSelector.__mro__[-2:])
for name in ("SelectSelector", "PollSelector", "EpollSelector", "DevpollSelector", "KqueueSelector"):
    factory = getattr(selectors, name, None)
    print(name, factory is not None)
    if factory is None:
        continue
    reader, writer = os.pipe()
    readable = End(reader)
    with factory() as selector:
        key = selector.register(readable, selectors.EVENT_READ, data="reader")
        print(key.fileobj is readable, key.fd == reader, key.events, key.data, selector.get_key(readable) == key)
        print(selector.select(0), len(selector.get_map()), readable in selector.get_map())
        selector.register(writer, selectors.EVENT_WRITE, "writer")
        print(events(selector.select(5)), events(selector.select()))
        os.write(writer, b"xy")
        print(sorted(events(selector.select(5))))
        print(selector.modify(writer, selectors.EVENT_WRITE, 7).data, sorted(events(selector.select(5)), key=str))
        print(os.read(reader, 1), len(selector.select(1)), os.read(reader, 1), len(selector.select(1)))
        print(selector.unregister(writer).data, writer in selector.get_map())
        start = time.monotonic()
        print(selector.select(0.05), 0.04 < time.monotonic() - start < 5, selector.select(-1))
        threading.Timer(0.05, os.write, (writer, b"later")).start()
        print(events(selector.select()), os.read(reader, 10))
        for wrong in (readable, reader, "none", -1, None):
            try:
                selector.register(wrong, selectors.EVENT_READ)
            except KeyError:
                print("KeyError")
            except ValueError as error:
                print(error)
        for mask in (0, 4, 7):
            try:
                selector.register(writer, mask)
            except ValueError as error:
                print(error)
        os.close(writer)
        print(events(selector.select(1)), os.read(reader, 1))
        print(selector.unregister(readable).data, len(selector.get_map()))
        for call in (selector.unregister, selector.get_key, lambda item: selector.modify(item, 1)):
            try:
                call(readable)
            except KeyError as error:
                print(type(error).__name__)
    print(selector.get_map())
    os.close(reader)

# A selector that is ready drives subprocess-like copying without spinning.
rows = []
pairs = [os.pipe() for _ in range(3)]
with selectors.DefaultSelector() as selector:
    for number, (reader, writer) in enumerate(pairs):
        os.write(writer, bytes([65 + number]) * 5)
        os.close(writer)
        selector.register(reader, selectors.EVENT_READ, number)
    while selector.get_map():
        for key, _ in selector.select():
            data = os.read(key.fd, 3)
            rows.append((key.data, data))
            if not data:
                selector.unregister(key.fd)
                os.close(key.fd)
print(sorted(rows))
