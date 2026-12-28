"""Compare builtin bytearray storage with a subclass and a writable view."""


class Packet(bytearray):
    pass


def append_byte(count: int) -> int:
    total = 0
    for i in range(count):
        data = bytearray(b"ab")
        data.append(i & 255)
        total += data[0] + data[2]
    return total


def append_subclass(count: int) -> int:
    total = 0
    for i in range(count):
        data = Packet(b"ab")
        data.append(i & 255)
        total += data[0] + data[2]
    return total


def export_subclass(count: int) -> int:
    total = 0
    data = Packet(b"ab")
    for i in range(count):
        view = memoryview(data)
        view[1] = i & 255
        if view.obj is data:
            total += data[0] + data[1]
        view.release()
    data.append(1)
    return total + data[2]


CASES = {
    "core.bytearray.append": (append_byte, 8224),
    "python.classes.builtin-container-bases": (append_subclass, 8224),
    "core.bytearray.subclass-view": (export_subclass, 8225),
}
