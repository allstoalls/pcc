# A shared layer for functions, closures and data

Status 2026-12-24: built, and used by OCaml, Scheme, Prolog, TypeScript and
Haskell. Their programs run in tests on macOS arm64. The tests replace the
managed runtime by an [observer](../../tests/java/object_execution.py) that counts
every object. The layer has not run on the real managed runtime, and no command
of pcc reaches it. "What is missing" below lists the rest.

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
| Values that are computed when needed, once | OCaml's `lazy` | Haskell, everywhere |
| Integers of all 64 bits (`wide.py`) | Haskell | |

A frontend checks its program and settles evaluation order, types and names.
Then it writes `terms`. The layer makes closures explicit (`lifting.py`), places
every clone and drop (`emission.py`) and emits PCC IR. The
[backends](../../pcc/backend/) are those of C and Python. No part of the layer
asks which language a program came from.

## Values

A value is one 64-bit word:

- lowest bit 1: an integer of 63 bits;
- lowest bits `10`: a constant without fields, such as `[]` or `True`;
- lowest bits `00`: a handle of the [managed contract](../../pcc/ir/managed.py).

So integers and constants never allocate, are never counted and are never
scanned. OCaml's `int` has the 63 bits of a word. An `Int` of Haskell has 64: its
operations test for the usual case where they stand, and only a result that
does not fit in 63 bits goes into a box. Unsigned numbers use the same boxes. Everything else is a managed object, whose references live in slots
that the collector traces.

## Memory with and without a collector

C, C++ and Rust free memory by rules of their own. Python, Java, Go and the
functional languages need a collector, at least for cycles. One process can hold
both kinds. The rule:

1. **One allocator, two kinds of ownership.** Both kinds of memory come from the
   same allocator. An object belongs to its language or to the collector, and
   never changes sides.
2. **The collector looks only at its own objects.** It finds references in the
   traced slots of managed objects and in handles. It never scans the memory of
   C, C++ or Rust, so their pointers cost it nothing.
3. **References cross through handles.** Code outside the managed heap holds a
   managed object through a handle, a registered cell. An owned handle is dropped
   exactly once: by the destructor in C++, by `Drop` in Rust, by generated code in
   the managed languages. A managed object that owns outside memory frees it in
   its finalizer.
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

**Delayed values** hold their code until they are first needed, then the value.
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

- **The real runtime.** pcc links the managed runtime only on Linux x86-64, and no
  command links it for these languages. Before one does, the time of Stage1 and
  Stage2 with and without them has to be measured.
- **Speed of allocation.** A new object takes about 0.2 µs with the observer, a
  field takes two words, and copying a handle allocates a cell. Programs that
  mostly allocate are therefore much slower than those of `ghc` or `ocamlopt`.
- **Large integers** exist only in Haskell's library, written in Haskell.
- **Cycles** wait for the collector's scan.
- **Threads.** A raised value is kept in one global.
- **A recursion that is too deep** ends the process without a message.
- **Platforms.** Windows has no output yet. Functions such as `sin` come from the
  platform's library.
- **Compile time.** A small program takes 5 to 20 seconds in the host compiler,
  most of it in the backend.

Each language lists its own limits: [OCaml](../../pcc/frontends/ocaml/README.md),
[Scheme](../../pcc/frontends/scheme/README.md),
[Prolog](../../pcc/frontends/prolog/README.md),
[TypeScript](../../pcc/frontends/typescript/README.md),
[Haskell](../../pcc/frontends/haskell/README.md).
