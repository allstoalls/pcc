# Python examples

Start with the [quick start](../README.md#quick-start). Run the commands
below from the checkout with pcc0. Each example lists the file name,
the command to run and the expected result.

- [Check integer precision and object lifetime](#python-semantics)
- [Run 10,000 virtual threads](#virtual-threads)
- [Store points as values](#value-types)
- [Handle a division error on an Apple GPU](#gpu-kernels)
- [Prove an identity for natural numbers](#proofs)

## Python semantics

This example checks integer precision, object identity and finalization order.
[CPython 3.15.3](compat/pcc1-cpython-replacement-matrix.json)
is the reference. Save the following program as `lifetime.py`.

```python
import weakref


class Node:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        print("freed", self.name)


node = Node("a")
ref = weakref.ref(node)
print(2 ** 100)
print(ref() is node)
del node
print(ref())
```

```bash
uv run pcc lifetime.py -o lifetime
./lifetime
```

On macOS arm64 the compiled program and CPython printed the same output.

```text
1267650600228229401496703205376
True
freed a
None
```

Optimizations must preserve Python behavior.

- **Python integers have arbitrary precision.** Small values use a fast
  path. Explicit types such as `pcc.i64` and [value fields](#value-types)
  have fixed widths.
- **Objects keep their identity and lifetime.** This covers `is`, `id`, weak
  references, `__del__`, resurrection and suspended generators and coroutines.
- **Unsupported code needs a diagnostic.** pcc must report what it cannot
  compile without handing the work to CPython.

The [feature inventory](../specs/features/python.json) records the scope of
each implementation. It covers generic annotation scopes, lazy type aliases
and subclasses of `bytearray` in specific cases. Subclasses of `complex`,
`enumerate` and `zip` still lack native layouts. Implementation status and
verification with pcc1 are tracked separately. See the
[semantics evidence](python-scorecard.md) and
[language checks](https://github.com/allstoalls/pcc/issues/164) for the
remaining CPython comparisons.

## Garbage collection

pcc uses one collector, written in Python. Work on object ownership and
finalization continues.

- **Reference counting** normally frees an object when its last reference
  goes away. The [lifetime example](#python-semantics) checks the order of
  finalization and weak-reference cleanup.
- **A generational cycle collector** handles objects that refer to each other.
  Most automatic collections examine only young containers.
- **Full collections run in bounded steps** with the program running in
  between, instead of one stop over the whole heap. In a multithreaded program
  they can run on a background thread.
- **Threads need no GIL.** Reference counts are atomic and containers are
  locked, so native threads can run Python code at the same time.

See the [collector reference](developer-reference.md#garbage-collection).

## Extensions to Python

These optional features extend Python. The table shows which parts of the
same source can also run under CPython.

| Feature | How a program uses it | On CPython |
|---|---|---|
| [Virtual threads](#virtual-threads) | Calls to `pcc.virtual_thread` | Not available |
| [Value types](#value-types) | The `@pcc.valueclass` decorator | Runs as a frozen dataclass |
| [GPU kernels](#gpu-kernels) | The `@gpu.kernel` decorator and `gpu.launch` | Not available |
| [Proofs](#proofs) | Types from `pcc.proof` | The checker itself runs there |

### Virtual threads

A virtual thread is a task that pcc's scheduler runs on a small pool of OS
threads. Waiting for a timer, channel or socket parks only that task. Save the
following program as `sleepers.py`. It uses ordinary function calls without
`async` or `await`.

```python
import pcc.virtual_thread as vt


def worker(number: int) -> int:
    vt.sleep_current(100)          # milliseconds; parks only this virtual thread
    return number


with vt.scope() as s:
    tasks = [s.spawn(worker, number) for number in range(10_000)]

print(sum(task.result() for task in tasks))
```

```bash
uv run pcc sleepers.py -o sleepers
./sleepers             # 49995000
```

The block ends when every task it started has ended. If a task fails, the others
are cancelled and the block raises that error. `vt.scope(timeout=5)` cancels the
tasks still running after five seconds and raises `TimeoutError`.

The 10,000 tasks each sleep for 100 ms, and the whole program finished in about
half a second on an M2 Max that was busy with other builds.
The [virtual thread API](virtual-threads.md)
works only in compiled programs. [pcc-gateway](https://github.com/allstoalls/pcc-gateway)
uses it for its HTTP server.

`async`/`await` and `asyncio` are supported too, with incomplete coverage.

One [request-handling comparison](performance/handler-asyncio-comparison.md)
used a pcc0-compiled program and asyncio on CPython 3.15.0. It measured
in-process request handling without network I/O.

| pcc | asyncio | pcc requests per second |
|---|---|---|
| 4 processes | 4 processes | About 15% more |
| 1 process | 1 process | 1–2% fewer |
| 1 process with 4 OS threads | 4 processes | 15–17% fewer |

### Value types

The `@pcc.valueclass` decorator defines an immutable class whose values
have no object identity. The compiler can keep their fields in registers.
Save this example as `points.py`.

```python
import pcc


@pcc.valueclass
class Point:
    x: int
    y: int


def walk(steps: int) -> Point:
    p = Point(0, 0)
    for i in range(steps):
        p = Point(p.x + i, p.y + 1)
    return p


end = walk(1_000_000)
print(end.x, end.y)
print(end == Point(499999500000, 1000000))
```

```bash
uv run pcc points.py -o points
./points
```

```text
499999500000 1000000
True
```

The loop in `walk` can create a million `Point` values without allocating
an object for each one. On CPython the decorator makes `Point` a frozen
dataclass, so the same file runs there with the same output.

Value types cannot be compared with `is`, define `__del__` or inherit from
another class. pcc reports such code as an error. A value that reaches
dynamically typed code is boxed into an object. Some conversions are
[incomplete](design/v-p1-val-contract.md). An `int` field is 64
bits wide, and storing a larger value raises `OverflowError`.

### GPU kernels

A function marked `@gpu.kernel` runs on the GPU, once per thread. pcc translates
it to Metal shader code, and the compiled program launches it through the system
Metal framework. The following program shows how the caller receives a
division error. Save it as `gpu_divide.py`.

```python
import struct

from pcc import gpu


@gpu.kernel
def divide(a: gpu.ptr_f32, b: gpu.ptr_f32, out: gpu.ptr_f32):
    i = gpu.thread_id_x()
    out[i] = a[i] / b[i]


a = struct.pack("<4f", 1.0, 2.0, 3.0, 4.0)
b = struct.pack("<4f", 2.0, 4.0, 8.0, 16.0)
out = bytearray(16)
gpu.launch(divide, a, b, out, count=4)
print(struct.unpack("<4f", out))

try:
    gpu.launch(divide, a, bytes(16), out, count=4)
except ZeroDivisionError as error:
    print("ZeroDivisionError:", error)
print(struct.unpack("<4f", out))
```

```bash
uv run pcc --gpu-backend=metal gpu_divide.py -o gpu_divide
./gpu_divide
```

```text
(0.5, 0.5, 0.375, 0.25)
ZeroDivisionError: division by zero
(0.5, 0.5, 0.375, 0.25)
```

The second launch divides by zero on the GPU. The program gets a Python
exception, and `out` keeps its earlier contents.

- **Kernel code** can use loops, integer and float arithmetic, `math.sqrt`,
  `math.exp`, and thread groups with shared memory and barriers.
- **Tensors** stay on the GPU between launches. Model weights can be used
  directly from a mapped file, without a copy.
- **Inference** is the first real use. [pcc-llm](https://github.com/allstoalls/pcc-llm)
  runs a small language model this way. In a test, 20 generated tokens and all
  their scores matched a CPU reference bit for bit.

Kernels need a Mac with Apple silicon and have been checked only in programs
compiled by pcc0. pcc does not move ordinary Python code to the GPU. See the
[interface](../pcc/gpu.py) and the
[design and results](design/pcc-local-model-architecture.md).

### Proofs

A proof can cover every input allowed by its assumptions. pcc includes a proof
checker whose definitions, statements and proofs are written in Python syntax.
Save the following example as `addition.py`.

```python
from __future__ import annotations

from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Nat, suc


def cong_suc[a: Nat, b: Nat](e: Eq[a, b]) -> Eq[suc(a), suc(b)]:
    match e:
        case Refl():
            return Refl()


def zero_plus(n: Nat) -> Eq[0 + n, n]:
    match n:
        case 0:
            return Refl()
        case _:
            return cong_suc(zero_plus(n - 1))
```

```bash
uv run python -m pcc.proof check addition.py
```

The return type of `zero_plus` is the claim that `0 + n` equals `n` for every
natural number, and its body is the proof by induction. If you change the claim
to `Eq[0 + n, n + 1]`, the checker rejects it. A small kernel rechecks every
step.

pcc uses the checker on its own garbage collector. In the
[collector model](../pcc/proof/handover.py), rechecking a group of objects
keeps everything reachable from a live reference. The checker also proves
properties of [functions extracted from the runtime source](research/agda-class-proof-checker-exploration.md#what-is-proved-about-the-source),
including how `_recheck_batch` marks objects after finalizers run.

The checker also [runs as a native program](research/agda-class-proof-checker-exploration.md#the-checker-as-a-native-program).
On macOS arm64, pcc0 compiled it with the self backend. All 426 tests in
the 2026-12-22 run passed with the native checker and CPython. A build
of the checker by pcc1 remains open. See the
[design and current state](research/agda-class-proof-checker-exploration.md)
for the scope of the proofs.
