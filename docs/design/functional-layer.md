# A shared layer for functions, closures and data

Status 2026-12-25: built, and used by OCaml, Scheme, Prolog, TypeScript and
Haskell. Their test programs run on macOS arm64 twice: with an
[observer](../../tests/java/object_execution.py) that counts every object, and on
pcc's managed runtime with its collector. Those of Haskell that need no C library
also ran on x86-64 Linux, with the observer only. All five enter through the shared
[program driver](../../pcc/driver/cli_functional_program.py). Native compiler
qualification and upstream project results are recorded separately.

## Why it exists

Five languages with different semantics need the same things from a compiler. The
layer, `pcc/ir/functional`, provides each of them once:

| Ability | First needed by | Also used by |
| --- | --- | --- |
| Required tail calls, also of unknown functions | Scheme | all |
| Closures, partial application, many arguments | OCaml | all |
| Compiled pattern matching (`matching.py`) | OCaml | Haskell |
| Type inference with levels (`pcc/frontends/inference.py`) | OCaml | Haskell |
| Raised values and handlers | OCaml | Scheme, TypeScript, Haskell |
| Continuations that can be entered again | Scheme | |
| Functions that stop and go on (`suspension.py`) | TypeScript | |
| Values that are computed when needed, once | OCaml's `lazy` | Haskell, everywhere |
| Integers of all 64 bits (`wide.py`) | Haskell | |
| Bytes, addresses, files in parts and C functions (`memory.py`) | Haskell | |

A frontend checks its program and settles evaluation order, types and names.
Then it writes `terms`. The layer makes closures explicit (`lifting.py`), places
every clone and drop (`emission.py`) and emits PCC IR. The
[backends](../../pcc/backend/) are those of C and Python. No part of the layer
asks which language a program came from.

## Values

A value is one 64-bit word:

- lowest bit 1: an integer of 63 bits;
- lowest bits `10`: a constant without fields, such as `[]` or `True`;
- lowest bits `00`: the address of a [counted object](../../pcc/ir/objects.py).

So integers and constants never allocate, are never counted and are never
scanned. OCaml's `int` has the 63 bits of a word. An `Int` of Haskell has 64: its
operations test for the usual case where they stand, and only a result that
does not fit in 63 bits goes into a box. Unsigned numbers use the same boxes.

An object has four words before its fields: the count of its owners, a word of
the runtime, its descriptor and the number of its elements. A field is one word.
The descriptor is static data and tells the collector where the slots are. That
of a function also holds the code, so a closure has only its captured values.

Most objects live briefly, so these rules keep them cheap:

- Generated code counts owners itself, without a call of the runtime.
- The program keeps up to 1024 dead objects of each size up to 16 words, and a
  new object takes the last one of its size. The runtime sets the limit and gets
  all of them back at the end. To the collector a kept object is a live one
  without slots.
- When the last owner takes an object apart, the fields move to it. Nothing is
  counted.
- Texts, floating-point constants and functions without captured values are
  static data.
- A delayed value gives its captured values to its code, so a long list can be
  freed while it is computed.
- Data of any depth is freed without recursion.

**The collector.** The [runtime](../../pcc/runtime/py/py_counted_objects.py)
allocates and frees these objects and finds the cycles among them. It collects
only when a program asks it for an object, never between two instructions of
generated code. Counts are not atomic, so the collector's own thread ends before
the first such object exists and does not come back. A collection starts after
2000 new objects by default. With three million live objects, collections took
0.66 of 1.05 seconds; a threshold of 20000 brought the whole run to 0.68.
[Proofs](../research/agda-class-proof-checker-exploration.md#objects-that-compiled-code-counts)
cover the runtime's source.

**Bytes.** A text is an object whose elements are bytes, and arrays of numbers use the
same one. Objects never move, so the bytes have an address that C code can take.
`memory.py` reads and writes numbers of each width, and fills, copies and compares
blocks, both in an object and at an address. An object lives while a variable
names it, so `keep` marks the last use of its address. The operation
`c_function(symbol, parameters, result)` calls C code, which gets addresses,
numbers of a fixed width and no counted object.

## Memory with and without a collector

C, C++ and Rust free memory by rules of their own. Python, Java, Go and the
functional languages need a collector, at least for cycles. One process can hold
both kinds. The rule:

1. **One allocator, two kinds of ownership.** Both kinds of memory come from the
   same allocator. An object belongs to its language or to the collector, and
   never changes sides.
2. **The collector looks only at its own objects.** It follows their slots. A
   count that no slot explains has its owner outside, in a frame, a global or
   another language, and keeps the object alive. So the collector never scans
   frames or the memory of C, C++ or Rust.
3. **A reference that crosses is an owned count.** It is given back exactly once:
   by the destructor in C++, by `Drop` in Rust, by generated code in the managed
   languages. Java holds its count in a [handle](../../pcc/ir/managed.py), a
   registered cell. A managed object that owns outside memory frees it in its
   finalizer.
4. **Counting first, scanning only for cycles.** An object whose last reference
   goes is freed at once. The scan exists for objects that refer to each other.
   A program whose data has no cycles needs none.
5. **Not allocating comes first.** Small integers, constants, calls of known
   functions and values that do not leave their function need no object at all.

A cycle that passes through memory outside the collector is not found. Such a
program must break it, as with `shared_ptr` in C++ or `Rc` in Rust.

## Calls and control

**Tail calls** release the frame in every backend, whatever the callee is
(`ret_tail_call` in PCC IR). A loop written as recursion runs in constant space.
Arguments beyond the registers travel in one object, because their place in the
caller's frame is gone.

**Raised values** return to the caller through a second path, which the caller
tests. This is not what C++ does and Java will do
([shared exceptions](shared-exception-unwinding.md)). A functional program raises
often, holds many owned values, and must drop each on the way. Functions that
cannot raise have no test.

**Continuations.** Only a program that captures one is put into
continuation-passing style, and in it only the functions that can reach a capture.
Its recursion then uses the heap.

**Functions that stop.** The body of a generator or `async` function is a
`Steps` term, and a `yield` or `await` in it is a `Suspend`. Only this body is put into continuation-passing style, with
the loops in it that can stop. The result is an object with the value and a
closure for the rest. The rest of the program keeps its direct form, also code
that calls a generator. A `try` whose body can stop protects each part of it anew.

**Delayed values** know their code until they are first needed, then the value.
Haskell's frontend finds the arguments that are always needed and does not delay
them.

## A later user: Python

Python programs can gain from the first ability. CPython stops at a recursion
limit because each call needs a frame. That limit is a property of CPython, not a
rule of the language, so pcc may go further. The plan:

1. A function that returns its own call, `return f(...)`, with no `with`, `try` or
   open generator around it, becomes a loop.
2. Then the same for calls of other compiled functions whose result is returned.
3. Values in locals are released before such a call and not after it. The
   traceback of a later exception lacks the frames that were released.

Each step needs a measurement on real Python programs first. Deep recursion that
is not a tail call needs a stack that grows, which is separate work.

## What is missing

- **Native qualification.** Measure Stage1 and Stage2 with and without the
  frontends. Run the command tests with the production collector on Linux
  x86-64 as well as macOS arm64.
- **Speed.** Allocation no longer dominates. The table below shows where three
  programs of `nofib` stand. The rest of the distance to `ghc -O0` is mostly
  calls of functions that are known only at run time, such as the methods of a
  type class. An object that ends just before a new one of its size could also
  be written in place.
- **Large integers** exist only in Haskell's library, written in Haskell.
  [One kernel](shared-integers.md) for all languages exists, but the layer does not use it yet.
- **Threads.** Counts are not atomic and a raised value is kept in one global, so
  only one thread may use these objects.
- **A recursion that is too deep** ends the process without a message.
- **Platforms.** Windows has no output yet. Functions such as `sin` come from the
  platform's library.
- **Compile time.** A small program takes 5 to 20 seconds in the host compiler,
  most of it in the backend.

Instructions executed on an Apple M-series Mac, 2026-12-24, with the observer as
the runtime:

| Program | pcc | `ghc -O0` | `ghc -O1` |
| --- | --- | --- | --- |
| `puzzle` | 2.1 G | 2.4 G | 0.6 G |
| `cryptarithm1` | 17 G | 18 G | 3.6 G |
| `kahan` | 15 G | 1.2 G | 0.07 G |

Each language lists its own limits: [OCaml](../../pcc/frontends/ocaml/README.md),
[Scheme](../../pcc/frontends/scheme/README.md),
[Prolog](../../pcc/frontends/prolog/README.md),
[TypeScript](../../pcc/frontends/typescript/README.md),
[Haskell](../../pcc/frontends/haskell/README.md).
