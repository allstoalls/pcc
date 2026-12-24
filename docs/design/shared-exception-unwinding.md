# Exceptions shared by the source languages

Status: design of 2026-12-24. Only the parts under "What exists" are built.

A thrown exception must leave any number of frames, give back what they own and
enter the right handler. pcc does this for C++ alone today. Java rejects `try`,
and an exception always ends a Java program. The aim is one mechanism in pcc
that Java uses next, and that Scala, Go, Rust and OCaml can use after it.

## What exists

- The backend marks the return address of a call that can throw
  ([self_backend_unwind.py](../../pcc/backend/self_backend_unwind.py)). The mark
  names a landing in the calling function, or lets the exception pass. A call
  without a mark cannot be crossed. The marks need no table and no linker
  support. arm64 and x86-64 have them. Nothing in them belongs to C++.
- The code that walks the frames belongs to C++. It is C text in
  [exception_runtime.py](../../pcc/frontends/cpp/exception_runtime.py), next to
  C++ allocation and type matching.
- The shared managed runtime already has a state for a class whose
  initialization failed (`pcc_rt_java_class_publish` with 0).

## The shared part

`pcc/ir/unwinding.py` emits one weak function into a module that needs it:

```text
void __pcc_unwind(ptr exception, ptr frame)
```

It reads the mark at each return address, starting at `frame`. A landing is
entered with `exception`, and the call does not return. At the first unmarked
return address, or at the end of the stack, it returns to the language, which
decides what an unhandled exception does.

- The exception is an opaque pointer. Allocation, type matching, handler
  counting and the report belong to the language.
- A call into another language has no mark, so an exception never crosses from
  one language to another. The walk also stops at the entry of a virtual thread
  and never reads its carrier's stack.
- C++ calls the same function and then terminates. Its walker text goes away.

A status word that the caller tests after every call was rejected. It costs every
normal return, and the [roadmap](../multilanguage-roadmap.md#convergence-contracts)
forbids turning exceptions into an error-return protocol.

## Java on top of it

**Throwing.** `throw` checks for null, takes ownership of the handle and calls
`__pcc_unwind`. When that returns, `PccRuntime.uncaught` prints the report and
ends the program, as now. Every `finally` block has run by then. The runtime
checks (null, bounds, cast, division) already throw through `PccRuntime` methods,
so they take the same path.

**What a landing gives back.** Two kinds of handles are owned by a frame:

- A local's slot holds null or an owned handle from the entry of the function.
  The landing that leaves the function drops every slot. A handler inside the
  function drops none.
- An owned operand waits in a temporary while later operands run. The lowerer
  keeps the list of these while it emits an expression. A call that can throw
  takes the current list, and its landing drops them in reverse order. Calls with
  the same list and the same handlers share one landing.

Parameters are borrowed, so the caller's landing gives them back.

**Handlers.** A landing inside `try` tests the `catch` types in order with the
existing subtype test. A match moves the handle into the parameter's slot.
Otherwise the exception goes on to the enclosing region of the function, or out
of it.

**`finally`.** The block is emitted once for each way out: the normal end, an
exception, and every `return`, `break` and `continue` that crosses it. A returned
value is computed before the block runs. A block that itself returns or throws
drops the exception it interrupted.

**Class initialization.** The landing of a static initializer publishes the
failed state, wraps anything but an `Error` in `ExceptionInInitializerError` and
throws it. A later use of the class throws `NoClassDefFoundError`.

**try-with-resources** is translated as JLS 14.20.3.1 defines it. The owned
library then needs `AutoCloseable` and suppressed exceptions.

**Checks.** The analyzer needs the rules for thrown types (JLS 11.2), unreachable
`catch` clauses (11.2.3, 14.22), multi-catch and rethrowing a parameter (14.20),
and definite assignment through `try` (16.2.15).

`synchronized` needs monitors and stays rejected. A failed allocation and an
exhausted stack still end the program.

## Order of work

Each step lands with its test.

| Step | Accepted when |
| --- | --- |
| 1. Move the walker into the shared module | The C++ exception tests pass unchanged on macOS arm64 and Linux x86-64 |
| 2. `throw` unwinds, without handlers | Every recorded Java program keeps its output and exit status |
| 3. `catch`, with operands given back | Programs with nested calls match the reference JVM, and a repeated call keeps no handle and no object |
| 4. `finally` | All ways out of nested `finally` blocks match the reference JVM |
| 5. Failed class initialization | Both errors and their order match the reference JVM |
| 6. try-with-resources | Close order and suppressed exceptions match the reference JVM |
| 7. Spark `common/sketch` | `Platform` and `CountMinSketchImpl` have no `try` blocker left |

A function with a landing saves every callee-saved register and keeps no value in
one. Before step 3 lands, measure the Java sketch benchmark with and without
marks, so that the cost for code that never throws is known.

## Later users

- **Scala** uses the Java rules unchanged.
- **Go** needs a landing in each function with `defer`. `recover` ends the walk.
- **Rust** needs a landing for each value with a destructor, and an end of the
  walk at `catch_unwind`.
- **OCaml** needs handlers only: its values have no destructors. Effect handlers
  resume a computation, so they need separate stacks and not this mechanism.
