from __future__ import annotations

"""User-facing markers for pcc GPU kernels.

These objects are compile-time markers.  Host CPython can import them so source
files remain inspectable, but pcc lowers ``@gpu.kernel`` functions only when a
device backend such as ``--gpu-backend=metal`` is selected.

A kernel runs once per thread id::

    @gpu.kernel
    def add(a: gpu.ptr_f32, b: gpu.ptr_f32, out: gpu.ptr_f32, n: gpu.u32):
        i = gpu.thread_id_x()
        if i < n:
            out[i] = a[i] + b[i]

    gpu.launch(add, a, b, out, n, count=n)

``gpu.launch`` takes the kernel, one argument per kernel parameter and the
number of thread ids as ``count``. A ``ptr_f32``, ``ptr_i32`` or ``ptr_u32``
argument is ``bytes`` or ``bytearray`` holding little-endian f32, i32 or u32
elements; a buffer the kernel writes must be a ``bytearray`` and is updated in
place when the launch has completed. In the kernel a buffer behaves as
``array.array`` with type code ``'f'``, ``'i'`` or ``'I'``: a negative index
counts from the end, an index out of range raises ``IndexError``, and storing
a value outside the element type raises ``OverflowError``.
Passing the same buffer to multiple parameters is rejected if any of those
parameters is written: the current copy-based launch packet cannot preserve
writable aliases. Reusing a buffer for read-only parameters is allowed.
Exactly ``count`` threads run, with thread ids 0 to ``count - 1``.

A ``ptr_bf16`` argument holds little-endian bfloat16 elements, two bytes
each, and is read-only: a kernel that stores into one is refused when it is
compiled. Reading an element gives the binary32 value whose high 16 bits it
is, exactly, so a subnormal value, an infinity and a NaN's payload are kept.
Model weights stored as bf16 are used as they are, with no f32 copy.

Arithmetic has Python's meaning, with binary32 floats (subnormal values
included, although the device's own float arithmetic flushes them) and
i32/u32 integers of a fixed type. An operation for which Python raises (a
division by zero, ``int()`` of NaN) raises the same exception from
``gpu.launch``, and an integer result outside its type raises
``OverflowError``. The exception of the lowest failing thread is raised, and
the caller's buffers are left unchanged.

A tensor keeps its elements on the device between launches::

    x = gpu.tensor(gpu.f32, data)     # a copy of bytes-like data
    y = gpu.zeros(gpu.f32, n)         # n zero elements
    gpu.launch(scale, x, y, n, count=n)
    gpu.launch(shift, y, y, n, count=n)
    result = y.read()                 # bytes, copied from the device
    x.release()

A launch binds a tensor's own device buffer, so nothing is copied between
the host and the device for it, and the same tensor may be passed for more
than one parameter, written ones included; a thread that reads an element
another thread of the same launch writes may see either value. ``len()`` of
a tensor is its number of elements, and a tensor of one element type cannot
be passed for a buffer of another. ``gpu.bf16`` tensors hold bfloat16
elements for ``ptr_bf16`` parameters. Buffers and tensors may be mixed in one
launch. When a thread raises, the tensors the kernel writes are left as they
were before the launch, as buffers are. ``release()`` gives the device memory
back once no launch or read that uses the tensor is still running; afterwards
a launch or ``read()`` with it raises ``ValueError``. Collecting a tensor
releases it the same way.

Weights can stay in a file::

    weights = gpu.map_file(path)                 # the whole file, no copy
    w = weights.tensor(gpu.f32, offset, count)   # count elements at offset
    gpu.launch(matvec, w, x, y, n, count=n)
    weights.release()

``gpu.map_file`` opens ``path`` as ``open(path, "rb")`` does, with its
exceptions, and maps the whole file read-only and shared: the device reads
the file's own pages, so a later write to the file is what the next launch or
``read()`` sees. The file must not shrink while it is mapped. ``len()`` of the
mapping is the file's size. A tensor over the file starts at a byte offset
that is a multiple of its element's size (2 for ``gpu.bf16``, else 4) and is
read-only: a launch whose kernel writes it raises ``TypeError``. The mapping is covered by device buffers of at most
``chunk_bytes`` bytes (by default the device's largest buffer), consecutive
ones sharing half of that, in whole pages; a tensor of at most that half
always lies in one of them, and a larger one that does not raises
``ValueError``. The mapping and every tensor made from it keep the file
mapped: it is unmapped once all of them are released or collected and no
launch or read that uses them is still running.

A module that imports ``math`` may call ``math.sqrt(x)`` and ``math.exp(x)``
in a kernel. The operand is converted to binary32. The square root is
correctly rounded and raises ``ValueError`` naming a negative operand. The
exponential is a fixed sequence of binary32 operations
(``pcc/kernel_ir/binary32.py``), at most 0.7943 binary32 steps from
``math.exp`` for a normal result and 0.8019 for a subnormal one; it raises
``OverflowError`` when a finite operand's result overflows binary32.

A kernel that reads a group position, declares shared memory, waits at a
barrier or shuffles runs in groups of threads::

    @gpu.kernel
    def row_sums(m: gpu.ptr_f32, out: gpu.ptr_f32, n: gpu.u32):
        row = gpu.group_id_x()
        lane = gpu.lane_id()
        acc = 0.0
        for j in range(lane, n, 32):
            acc = acc + m[row * n + j]
        other = gpu.shuffle_xor(acc, 16)
        acc = acc + other
        other = gpu.shuffle_xor(acc, 8)
        acc = acc + other
        other = gpu.shuffle_xor(acc, 4)
        acc = acc + other
        other = gpu.shuffle_xor(acc, 2)
        acc = acc + other
        other = gpu.shuffle_xor(acc, 1)
        acc = acc + other
        if lane == 0:
            out[row] = acc

    gpu.launch(row_sums, m, out, n, count=(32, rows), group=(32, 1))

``count`` is then the grid of threads and ``group`` the shape of a group,
each an int or a tuple of one to three ints (missing dimensions are 1); each
dimension of ``count`` is a multiple of the same dimension of ``group``, a
group has at most 1024 threads, a kernel that shuffles has a multiple of 32,
and a launch has at most 2**20 groups. ``thread_id_x``, ``thread_id_y`` and
``thread_id_z`` are the thread's position in the grid, ``local_id_*`` its
position in its group and ``group_id_*`` its group's position in the grid.
A thread's index in its group counts x first, then y, then z, and
``lane_id()`` is that index modulo 32. ``s = gpu.shared(gpu.f32, 256)``, as
one of the first statements of the kernel, declares an array of a literal
number of zero elements that the group's threads share, at most 32752 bytes
in all. ``gpu.barrier()`` waits until every thread of the group has reached
it. ``x = gpu.shuffle_xor(v, mask)`` gives each thread the ``v`` of the
thread whose index in the group differs from its own in the bits of
``mask``; ``x = gpu.shuffle_down(v, delta)`` that of the thread ``delta``
after it in its run of 32, or its own ``v`` past the end of the run. The
offset is in ``range(32)``, else ``ValueError`` is raised. Barriers and
shuffles are statements of the kernel's body, or of a ``for`` loop over a
range whose bounds, like the offsets, are computed from literals, scalar
parameters, ``group_id_*`` and the variables of such loops, and that has no
``break`` or ``continue``: every thread of a group reaches each of them.

Its Python meaning: the groups run one after another in the order of their
index, x first; in a group the barriers and shuffles divide the kernel into
phases, and each phase runs for each thread in order of its index in the
group before the next phase starts. A thread reads an element another thread
writes in the same phase is not ordered by that meaning, and may see either
value. A launch raises the exception of the first thread to raise in that
order.

Kernels may be defined in any module of a program. A kernel is launched from
the module that defines it, and only such a module may import ``pcc.gpu``:
a module that names another module's kernel, or imports ``pcc.gpu`` and
defines no kernel, is refused when it is compiled. The program has one device
context: a tensor or mapping one module makes works with the launches of
every other module.
"""


class _GpuType:
    def __init__(self, name: str) -> None:
        self.name = name

    def __repr__(self) -> str:
        return "gpu." + self.name


ptr_f32 = _GpuType("ptr_f32")
ptr_i32 = _GpuType("ptr_i32")
ptr_u32 = _GpuType("ptr_u32")
ptr_bf16 = _GpuType("ptr_bf16")
i32 = _GpuType("i32")
u32 = _GpuType("u32")
f32 = _GpuType("f32")
bf16 = _GpuType("bf16")


def kernel(fn):
    fn.__pcc_kernel_ir_entry__ = True
    return fn


def thread_id_x() -> int:
    raise RuntimeError("pcc.gpu.thread_id_x() is only valid inside a GPU kernel")


def thread_id_y() -> int:
    raise RuntimeError("pcc.gpu.thread_id_y() is only valid inside a GPU kernel")


def thread_id_z() -> int:
    raise RuntimeError("pcc.gpu.thread_id_z() is only valid inside a GPU kernel")


def local_id_x() -> int:
    raise RuntimeError("pcc.gpu.local_id_x() is only valid inside a GPU kernel")


def local_id_y() -> int:
    raise RuntimeError("pcc.gpu.local_id_y() is only valid inside a GPU kernel")


def local_id_z() -> int:
    raise RuntimeError("pcc.gpu.local_id_z() is only valid inside a GPU kernel")


def group_id_x() -> int:
    raise RuntimeError("pcc.gpu.group_id_x() is only valid inside a GPU kernel")


def group_id_y() -> int:
    raise RuntimeError("pcc.gpu.group_id_y() is only valid inside a GPU kernel")


def group_id_z() -> int:
    raise RuntimeError("pcc.gpu.group_id_z() is only valid inside a GPU kernel")


def lane_id() -> int:
    raise RuntimeError("pcc.gpu.lane_id() is only valid inside a GPU kernel")


def shared(dtype, size: int):
    raise RuntimeError("pcc.gpu.shared() is only valid inside a GPU kernel")


def barrier() -> None:
    raise RuntimeError("pcc.gpu.barrier() is only valid inside a GPU kernel")


def shuffle_xor(value, mask: int):
    raise RuntimeError("pcc.gpu.shuffle_xor() is only valid inside a GPU kernel")


def shuffle_down(value, delta: int):
    raise RuntimeError("pcc.gpu.shuffle_down() is only valid inside a GPU kernel")


def launch(kernel, *args, count, group=None) -> None:
    raise RuntimeError(
        "pcc.gpu.launch() must be lowered by pcc --gpu-backend=metal"
    )


def tensor(dtype, data):
    raise RuntimeError(
        "pcc.gpu.tensor() must be lowered by pcc --gpu-backend=metal"
    )


def zeros(dtype, count: int):
    raise RuntimeError(
        "pcc.gpu.zeros() must be lowered by pcc --gpu-backend=metal"
    )


def map_file(path, chunk_bytes=None):
    raise RuntimeError(
        "pcc.gpu.map_file() must be lowered by pcc --gpu-backend=metal"
    )


def run_add_f32_demo() -> int:
    raise RuntimeError(
        "pcc.gpu.run_add_f32_demo() must be lowered by pcc --gpu-backend=metal"
    )
