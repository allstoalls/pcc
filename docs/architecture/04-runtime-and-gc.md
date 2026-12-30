# 04 · Runtime Object Model & GC

The runtime is what pcc-compiled Python links against. It is written in pcc-Python under `pcc/runtime/py/*.py` and compiled by pcc itself into `libpy_runtime_pcc_py.a` (this is what makes the runtime part of the self-host story). The C implementation was removed; `pcc/runtime/src/` keeps only a few headers, and `py_libpython.c` remains as the cpython-compat bridge. Modules named `freestanding_*` (collectors, allocator, threads) use no Python object model of their own and export every function through `@c_abi_export`. The object-header and class-layout notes below still cite the historical C headers.

## Object header (every heap object)

```mermaid
classDiagram
    class PyObjectHeader {
        +int64 refcount    : offset 0
        +int32 type_tag    : offset 8
        +int32 flags       : offset 12
    }
    note for PyObjectHeader "16 bytes. py_runtime.h:74\ntype_tag ∈ PyTypeTag (PY_TYPE_STR==4, LIST==5, DICT==6, INSTANCE==11, ...)\nuser classes start at PY_TYPE_USER (100)+n"
```

- Header layout: `py_runtime.h:74`. Type tags `enum PyTypeTag`: `py_runtime.h:14` (`NONE=0, BOOL=1, INT=2, FLOAT=3, STR=4, LIST=5, DICT=6, TUPLE=7, SET=8, FUNC=9, CLASS=10, INSTANCE=11, EXC=12, …, VALUEBOX=200`; user classes `PY_TYPE_USER=100 + n`).
- Flags `py_internal.h:13` — `IMMORTAL`, `GC_TRACKED`, `FINALIZED`, plus per-backend GC color/age bits (`GC_WHITE/GRAY/BLACK`, `GC_YOUNG/OLD/REMEMBERED`, `GC_RELOCATION_*`, `GC_ZPAGE_ALLOC`). Under `PCC_WITH_THREADS=1` these go through atomic accessors (`py_internal.h:34`); default build is non-atomic.

## Class & instance layout

`PyClassObject` is **120 bytes** (`py_internal.h:406`), mirrored exactly in `py/py_class.py`. Layout drift between the two is a recurring bug class, so the offsets are pinned:

| offset | field | offset | field |
|---:|---|---:|---|
| 0 | header (16B) | 64 | `methods` |
| 16 | `name` | 80 | `field_names` |
| 32 | `bases` | 88 | `instance_size` |
| 48 | `mro` (C3) | 96 | **`del_method`** |
| 56 | `n_methods` | 104 | **`attrs`** |
| 92 | `type_tag_alloc` | 112 | **`metaclass`** |

Built `pcc_gc_alloc(sizeof(PyClassObject), PY_TYPE_CLASS, 0)` at `py_class.c:351`; MRO via C3 linearization.

## Exception model — return-code, **no stack unwinding**

There is no Itanium-style unwinding. `py_raise(exc)` stashes the exception in a thread-local slot and **returns normally**; generated code must check `py_err_occurred()` after any call that can raise and branch to its error path. Missing that check turns into "compiled fine, produced no output".

```mermaid
sequenceDiagram
    participant Gen as generated code
    participant RT as runtime (py_exc_tls.c)
    Gen->>RT: call py_something()
    RT->>RT: py_raise(exc) → TLS slot set, returns
    RT-->>Gen: returns normally
    Gen->>RT: py_err_occurred()?
    alt pending
        Gen->>Gen: goto error path (cleanup / propagate)
    else clear
        Gen->>Gen: continue
    end
```

- `py_raise()` `py_exc_tls.c:114` (normalizes, sets `__context__` chaining, stores in TLS); `py_err_occurred()` `:152`; `py_current_exception()` `:157`; `py_clear_exception()` `:162`.
- `PyExceptionObject` carries `exc_class`, `message`, `cause`, `context`, growable `traceback` (`py_internal.h:720`). Builtin exception tags at `py_runtime.h:51` (`VALUEERROR=2, TYPEERROR=3, KEYERROR=4, …`).

## Garbage collection: current architecture

pcc has one collector: reference counting with a cycle collector, as CPython.
There is no selection, and the runtime does not read `PCC_GC_BACKEND`. No
object moves. Function and file names below are the authority; re-check them
before relying on a line here.

A local keeps its object alive through the object's count, so a collection
reads no stack frame. Compiled code registers no frame when it is emitted
directly, and an object carries a precise stack-map table only with
`PCC_PRECISE_STACKMAP_TABLES=1`.

### Loads and stores

- `pcc_gc_load_ptr(owner, slot)` is a plain load.
- `pcc_gc_store_ptr` / `pcc_gc_store_field_ptr` (instance fields) write a
  slot and count the new and the old value. They take inline atomic owner
  fast paths (`_gc0_owner_fast_path` in `py_obj.py`); fields and containers
  take their own container lock when `pcc_gc_list_container_mode` is set, the
  graph lock otherwise.
- `pcc_gc_store_root` writes a root slot (frame, global, temporary root).

### Counting and collecting

- Atomic reference counts (`pcc_gc_refcount_atomic`, set
  without the provenance probe). A count reaching zero runs `__del__` and
  frees at once, on the releasing thread.
- Cycle collector `_collect` in `freestanding_gc_cycle_collector.py`:
  stop the world, take the default table lock, compute each tracked node's
  count minus its internal edges, mark from the positive ones and the
  runtime roots; the rest is the unreachable batch. Each batch member is
  held (one reference, `_COLLECTOR_HELD`, discounted by both verdicts);
  weak links are cleared and callbacks queued
  (`py_weakref_queue_gc0_candidates`); if any callback or finalizer must run
  (`py_user_del_pending`), the table lock and the world are released while
  they run, then the world stops again and the batch alone is rechecked
  (resurrection, `_recheck_batch`): a reference from any object outside it
  keeps a member, even when that object became garbage meanwhile, because it
  is not freed with the batch
  ([proof](../research/agda-class-proof-checker-exploration.md#no-interleaving-frees-a-reachable-object)). Refs without callbacks are cleared late
  (`py_weakref_clear_gc0_candidates`), referents are cleared, members are
  freed, and survivors drop their hold after the world resumes.
  `py_gc_collecting` keeps other collections out meanwhile.
- A young collection looks only at objects tracked since the last one. A full
  collection of a large heap runs in bounded stops, or on a collector thread
  beside the program (`freestanding_gc_cycle_incremental.py`); a young
  collection then decides about its candidates.
- An immortal object is not tracked. Its count does not move, so the cycle
  collector must not judge it by its count.

### Stopping the world

`pcc_stop_the_world` / `pcc_resume_world` nest by depth; each outermost stop
takes a new epoch (`pcc_thread_world_stop_epoch_held`). Compiled code polls
`pcc_thread_stop_requested` with a plain (monotonic) load; the slow path
acquires. Threads blocked in the kernel count as parked.
`pcc_thread_world_release_held` / `pcc_thread_world_reacquire_held` resume a
held world at every depth and restore it, for user code.

### Measuring

All runtime measurement goes through `scripts/pcc_perf.py` (its docstring is
the manual); arms, caches and the ledger live under `PCC_PERF_HOME`, outside
the repository. Measure only with no build or test running, on an idle
machine.

```bash
export PCC_PERF_HOME=<outside the repo>
uv run --no-sync python scripts/pcc_perf.py arm A            # seal HEAD, build, check every primitive on 5 GCs
uv run --no-sync python scripts/pcc_perf.py arm B --with <changed path>   # HEAD + working-tree files
uv run --no-sync python scripts/pcc_perf.py prim B --against A --pairs 5  # per-primitive change; * = all pairs agree, |d| >= 3%
uv run --no-sync python scripts/pcc_perf.py ab A B --pairs 5             # request A/B with an unchanged control collector
uv run --no-sync python scripts/pcc_perf.py table A                      # every collector, 1 and 4 workers, vs GC0 and asyncio
```

`arms/<name>/native_stats prim <op> 200 2000 4` prints the collector telemetry (stopped-world count
and time, sweep pass nodes and time, recheck calls). Before attributing a
change, confirm it changes the measured code (diff the emitted IR or the
archive's `__text`). HTTP throughput uses the gateway's own client:
`../pcc-gateway/benchmark_native.py 100 0 100 --summary`; CPython asyncio on the same workload
is the target (about 87,000-90,000 requests/s on the reference Mac).

## Key files

| Path | Role |
|---|---|
| `pcc/runtime/py/py_gc_backend.py` | configuration, object frees |
| `pcc/runtime/py/py_obj.py` | stores, counts, `gc.collect()` entry |
| `pcc/runtime/py/freestanding_gc_cycle_collector.py` | cycle collector |
| `pcc/runtime/py/freestanding_gc_cycle_incremental.py` | full collection in bounded stops |
| `pcc/runtime/py/freestanding_gc_cycle_slots.py` | what each kind of object refers to |
| `pcc/runtime/py/freestanding_gc_tracking.py` | tracked objects and generations |
| `pcc/runtime/py/freestanding_allocator.py` | slabs and records |
| `pcc/runtime/py/freestanding_thread_kernel_pthread.py` | stop-the-world, safepoints |
| `pcc/runtime/py/py_weakref.py`, `py_dunder.py`, `py_gen.py` | weak refs, finalizer dispatch |
| `scripts/pcc_perf.py` | runtime and collector measurement |
| `docs/refs_docs/` | reference collectors |
