import gc

import viewprobe
from viewprobe import Export


def layout(view):
    return (view.format, view.itemsize, view.ndim, view.shape, view.strides, view.nbytes, view.readonly,
            view.c_contiguous, view.f_contiguous, view.contiguous)


plain = Export(0)
view = memoryview(plain)
print(layout(view), view.tobytes(), view[2:5].tobytes(), view.obj is plain, plain.held)
part = view[6:]
view.release()
print(plain.held, bytes(part), len(part), part.obj is plain)
part.release()
print(plain.held, viewprobe.released())

grid = Export(1)
with memoryview(grid) as view:
    print(layout(view), view.tolist(), view[1, 2])
    view[1, 2] = 40.25
    print(view.tolist(), grid.held, memoryview(view) == view)
    copy = view.cast("B")
    print(copy.nbytes, copy.obj is grid, bytes(copy[:8]) == view.tobytes()[:8])
    try:
        view[0, 0] = "x"
    except TypeError as error:
        print("TypeError", error)
print(grid.held)
copy.release()
print(grid.held, memoryview(grid).tolist()[1])

turned = Export(2)
view = memoryview(turned)
print(layout(view), view.tolist(), len(view.tobytes()), view == memoryview(turned))

one = Export(3)
view = memoryview(one)
print(layout(view), view.tolist(), view[()], view.tobytes() == (7).to_bytes(8, "little"))

records = Export(4)
view = memoryview(records)
print(view.format, view.itemsize, view.shape, view.nbytes, view[1:].format)
try:
    view.tolist()
except NotImplementedError as error:
    print("NotImplementedError", error)

empty = Export(5)
view = memoryview(empty)
print(layout(view), view.tolist(), view.tobytes())
view.release()
print(empty.held)

for kind in (6, 7):
    refused = Export(kind)
    try:
        memoryview(refused)
    except (BufferError, ValueError) as error:
        print(type(error).__name__, error, refused.held)

for wrong in (3, None, "text", [1]):
    try:
        memoryview(wrong)
    except TypeError as error:
        print("TypeError", error)

for exporter in (plain, grid, records):
    view = viewprobe.from_c(exporter)
    seen = viewprobe.describe(view)
    print(seen[:6], seen[6] is exporter, seen[7], viewprobe.describe(view)[:6] == seen[:6])
print(viewprobe.describe(memoryview(b"abc"))[:7])


class Named(Export):
    def __new__(cls, kind, name):
        made = super().__new__(cls, kind)
        made.name = name
        return made


named = Named(1, "grid")
view = memoryview(named)
print(view.obj.name, view.shape, named.held)
del view
gc.collect()
print(named.held)
views = [memoryview(named)[i:] for i in range(2)]
print(named.held, [v.shape for v in views])
views.clear()
gc.collect()
print(named.held, bytes(plain), bytearray(plain), b"-".join([plain, plain]))
