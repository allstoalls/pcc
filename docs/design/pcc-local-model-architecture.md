# Local-model mode: architecture for Harness, Strata compatibility and the device layer

Status: proposed architecture, 2026-11-12. Layer 0, the Kernel IR packet path
of M1, the public annotated-kernel CLI of M1a and the M4 evidence (fences,
fence-driven release, file-backed no-copy weights and a foreign Strata kernel)
execute on a real device with host pcc0.
Section 5 records the M5 engine results from before the package split.
The Harness half of M5 and native pcc1 qualification remain open.

Maintainer direction of 2026-11-12, translated: Metal is the first GPU device,
and the architecture for a local-model mode that supports Strata and Harness
must be built.

Background and evidence identities are in
[the GPU capability exploration](../research/gpu-capability-mojo-strata-exploration.md).
Claim levels and the Kernel IR contract stay in
[pcc-gpu-next-work.md](pcc-gpu-next-work.md) and
[pcc-kernel-ir.md](pcc-kernel-ir.md).

## Goal

A Harness built by pcc1 can run its agent turns on a model that executes on the
local machine, with pcc and pcc-gui as the owners underneath. "Supports Strata"
is not one thing; it is five separable seams, listed in section 4, and only the
first is needed for a first working mode.

M3 reaches the goal with an external engine. With a pcc engine underneath, the
model's context window must hold the Harness's own prompt, its system prompt
and tool definitions (Strata's profile records about 29K tokens for the
upstream Harness). That is M6's exit evidence. M5's small models check the
same route and the refusal of a turn that does not fit, not an agent turn (see
L4 and step H of the M5 plan).

## 1. Layers

```text
L6  product surface      pcc-gui views: model choice, download, engine status
L5  serving surface      optional loopback OpenAI/Anthropic endpoints (pcc-gateway)
L4  inference interface  Harness ModelProvider: explicit route, streaming, cancel
L3  model runtime        tokenizer, layer program, KV state, sampling
L2  tensors and weights  device buffers, no-copy weight pages, fences
L1  kernels              device code: Kernel IR output or labeled foreign source
L0  device layer         open / buffer / pipeline / dispatch behind a C ABI
```

PCC owns the device interface, kernel compilation and generic tensor,
mapping and lifetime primitives in L0–L2. The separate `pcc-llm` project
owns the model kernels, checkpoint layout, L3 engine and model tests.
Applications import `from pcc_llm import engine` after installing the
package or adding its source root to `PCC_PACKAGE_SITE`. The compiler
does not require the model package.

Paths under `pcc_llm/` and `tests/local_model/`, both
`tests/gpu_hardware/test_local_model_*.py` files and
`scripts/llama2c_models.py` below are relative to the `pcc-llm` repository.
The GPU compiler, device and generic kernel tests are relative to PCC.

A layer may only call the layer directly below it and the compiler intrinsics.
Layers 0 to 3 are freestanding pcc-Python or pcc-compiled Python with no
Python-object type in any device-facing signature. Layers 4 to 6 are ordinary
pcc-compiled Python.

### L0 device layer (exists)

`pcc/gpu_runtime/metal_device.py` is the first device. Its C ABI is the
device contract every later device must offer in the same shape:

```text
open(context_out)                                   close(context)
buffer_create / buffer_contents / buffer_length / buffer_release
buffer_wrap(pages, nbytes, buffer_out)              no-copy, page-aligned
pipeline_create(source, function, pipeline_out, diagnostic, capacity)
pipeline_create_constants(source, function, constants, constant_count,
                          pipeline_out, diagnostic, capacity)
set_math_mode(mode)                                 safe / relaxed / fast
pipeline_limits(pipeline, limits_out)               pipeline_release
dispatch_sync(pipeline, bindings, binding_count, grid, threads)
event_create / event_release / event_value(event, value_out)
event_wait(event, value, timeout_ms)                event_signal(event, value)
dispatch_async(pipeline, bindings, binding_count, grid, threads,
               fence, command_out)                  command_finish(command)
set_wait_hooks(enter, leave)                        around blocking waits
queue_create(queue_out) / queue_release(queue)
dispatch_async_queue(queue, pipeline, bindings, binding_count, grid,
                     threads, fence, command_out)
retire_init(retire, retire_bytes)
release_after(retire, kind, handle, extent, event, value)
retire(retire, released_out)                        never blocks
retire_wait(retire, timeout_ms, released_out)
file_map(path, offset, nbytes, pages_out, mapped_out)  read-only, shared
buffer_max_length()                                 device's largest buffer
buffer_wrap_chunks(pages, mapped, span, overlap, buffers, capacity, count_out)
chunk_locate(mapped, span, overlap, offset, length, location_out)
```

The asynchronous calls order work with shared events (`MTLSharedEvent`), the
design Modular's open-source Metal driver uses for its events
(`Target/lib/Metal/Event.cpp`, `Queue.cpp`); the idea is reimplemented here,
no code is copied. A fence record names an optional event and value the
command buffer waits for on the GPU before its dispatch, and the event and
value it signals afterwards. No Objective-C block is needed: the host either
reads the signaled value or blocks in `waitUntilSignaledValue:timeoutMS:`, and
a timeout is an in-band status.

Rules that are part of the contract, not of the Metal implementation:

- Every call returns a status; an unavailable device is an in-band status,
  never a silent success and never a fallback to another device or the CPU.
- A launch is validated completely before anything is encoded. A malformed
  packet or a threadgroup wider than the pipeline allows is refused.
- The caller owns buffers and pipelines; the device layer keeps no table.
- No signature carries a managed object. Buffers are raw device handles.
- The device-code dialect is an explicit input and is echoed in the result.
  A default chosen by the platform from properties of the executable is not
  acceptable: the same kernel must compile the same way from any launcher.

A whole launch can also travel as one self-describing packet
(`launch_packet`, `packet_main`). `pcc/gpu_runtime/metal_host.py` encodes it
and runs the launcher as a child process; `pcc/kernel_ir/metal_device_launch.py`
encodes a validated Kernel IR launch plan. The packet is the serialized form of
the packed-argument contract and the unit a result manifest hashes.
The annotated-kernel CLI instead calls `pcc_metal_device_launch_packet` directly
inside its native executable; it does not need that child-process adapter.
The owned host runtime calls Apple's `newLibraryWithSource:options:error:`,
an accepted platform boundary since 2026-11-23 (section 6):
`device_owner=pcc-metal-device` names the host adapter, not ownership of the
system's shader compiler or GPU machine-code generation.

Asynchronous launch with a shared-event fence exists as a prototype (see M4).
An asynchronous command buffer does not retain its bindings
(`commandBufferWithUnretainedReferences`); a fence decides when they may go.
Release driven by a fence uses a retire record the caller owns: each entry is
an object or a page range with the event value that protects it, `retire`
releases the ready entries in insertion order without blocking, and
`retire_wait` drains with an in-band timeout. `buffer_wrap` makes a no-copy
shared buffer over page-aligned caller pages; the record releases the buffer
before it unmaps the pages. A context has one default queue and can create
more on its device (`queue_create`, `dispatch_async_queue`); commands on one
queue run in commit order and shared events order work across queues. Each
blocking wait of a context (`event_wait`, so `retire_wait`, `command_finish`
and `dispatch_sync`) runs between the context's wait hooks; a pcc program
installs `pcc_thread_blocking_enter`/`pcc_thread_blocking_leave`, so a stop of
the world walks the waiting thread's stack instead of waiting for the device.
The `@gpu.kernel` host helper runs its packet launch in the same blocked state.
Weights come from a file without a copy. `file_map` maps a page-aligned file
range read-only and shared, so the device reads the file's page cache, and the
mapping is unmapped as a retire page entry. `buffer_wrap_chunks` covers the
mapping with no-copy buffers of at most `span` bytes (0 is the device's
`maxBufferLength` in whole pages) that overlap by `overlap` bytes, so a tensor
of at most `overlap` bytes lies whole in one chunk; `chunk_locate` names that
chunk and the tensor's offset in it, which is the buffer binding's offset.
A function that declares function constants is refused in band by
`pipeline_create` (`STATUS_FUNCTION_NEEDS_CONSTANTS`); Metal's own validation
aborts the process when a pipeline is built from it unspecialized.
`pipeline_create_constants` specializes it from records of index,
`MTLDataType` (bool, int, uint, float) and value; a record Metal rejects is
`STATUS_CONSTANTS_REJECTED` with Metal's text. `set_math_mode` sets
`MTLMathMode` for later pipelines; without it the compile options' default is
fast math, whose division is not correctly rounded.
Still missing at L0 and required by the layers above: device identity fields
other than the largest buffer (family, memory limits) for the fit decision,
and residency control of chunks.

### L1 kernels

Device code has two legal sources, and a result must say which one ran:

- `kernel_source=pcc-kernel-ir`: Metal source emitted by
  `pcc/kernel_ir/metal_finalize.py` from validated Kernel IR.
- `kernel_source=foreign-msl-asset`: Metal source written elsewhere, vendored
  with its license notice and content hash.

Either way a kernel is admitted only as a record: source hash, entry function,
binding signature (index, kind, element type, access), thread and grid policy,
and a CPU oracle. No CPU oracle means no correctness claim, as today.

`pcc/kernel_assets/` holds the foreign assets. The first is Strata's RMSNorm
(`hy4_flash_common.metal` and `hy4_flash_norm.metal`, MIT, commit
`781d7d55abe3`), vendored byte for byte with its license.
`pcc/kernel_assets/strata_rmsnorm.py` is its record: the upstream paths and
SHA-256 of each file, the library order behind pcc's prelude, language version
3.0 and safe math, and for `hy4_flash_rmsnorm` and `hy4_flash_rms_part` the
function constant, bindings, threads and grid. Its CPU oracle follows the
kernel's fixed reduction tree in binary32. `library_source` refuses a file
whose hash differs from the record.

#### Public annotated-kernel entry (M1a)

`@gpu.kernel` / `gpu.launch` is a bounded Python frontend to Kernel IR, not
whole-program GPU execution. `pcc/kernel_ir/entry.py` extracts kernels and
rewrites launch calls into `gpu_host_launch.py` helpers. The normal Python
pipeline compiles those helpers and links the owned `metal_device.o`; MSL is
embedded in the executable, while `.gpu/*.metal` remains inspectable evidence.
No `.air`, `.metallib`, Objective-C bridge or external host compiler is used
on this route. The CLI's inspection sidecars may be removed before execution.
A program that imports other modules (the standard library or local ones) is
a multi-module compile. Every module that defines a kernel is rewritten: the
entry's rewritten source is written to `<output>.gpu/`, another module's to
`<output>.gpu/<module>/`, and each is compiled in place of its module under
the same name; `metal_device.o` joins the link as an object input (E4). A
kernel is launched from its own module. A module that names another module's
kernel (an import of it, an attribute of the module, or a star import from
it) is refused at compile time with the names it uses. So is a module that
imports `pcc.gpu` and defines no kernel: nothing rewrites it, and it would
fail with `ModuleNotFoundError` when it runs. The compile adds one more
module, `_pcc_gpu_host`, written to `<output>.gpu/`. It holds the program's
device context, its tensor and mapping types, the launch helper and one
pipeline slot for each kernel of the program. Every rewritten module
imports from it the names it uses, so a tensor or mapping that one module
makes works with every module's launches. A program that already has a
module of that name is refused. A rewritten module's launchers and imports
follow its docstring and `from __future__` imports, which stay first.
The launch helper runs its device call in the runtime's blocked state.
A launch may also bind device-resident tensors in place (E2a) and tensors
over a mapped file (E2b); see L2.

A kernel body may use `for` over `range(...)`, `while`, `break` and
`continue` with Python's meaning. The `range` bounds are i32/u32 expressions
evaluated once before the loop, the step is a nonzero integer literal, and the
loop counts in a 64-bit integer, so the last step cannot overflow. The loop
variable is a new name, read-only and local to the body; it is copied from the
counter on each iteration. `for`/`while` with `else`, other iterables, a
computed step, assignment to the loop variable, its use after the loop, and
`break`/`continue` outside a loop are refused when the kernel is lowered, and
again by the Kernel IR validator.

Arithmetic has Python's meaning in binary32. `/` is true division, with
integer operands converted to binary32 first; in `+`, `-` and `*` with a
binary32 operand an integer operand is converted the same way. Integer `+`,
`-`, `*`, `//` and `%` are exact, on i32 and on u32, and a result outside the
operands' type raises `OverflowError` (`-2**31 // -1` and `0 - 1` on u32
included). They are refused on a mix of i32 and u32, except for a literal that
fits the other operand's type; `//` and `%` are also refused on f32. Unary `-`
of a binary32 value and `abs()` of one are exact for NaN and -0.0; on i32 they
raise `OverflowError` for -2**31, and negating a u32 value is refused.
`and`, `or` and `not` take bool values and short-circuit as Python's do.
`min()` and `max()` take two or more values of one type and keep the first of
equal or unordered values, so a NaN is kept only when it comes first. `float()`
converts. `int()` of an f32 truncates; it raises `ValueError` for NaN and
`OverflowError` for an infinity or a result outside i32. `int()` of a u32
above the i32 maximum raises `OverflowError`. A comparison compares the two
numbers exactly: i32 against u32 in 64 bits, and binary32 against an integer
that binary32 cannot hold exactly through `pcc_rt::cmp_*`. A name keeps the
type of its first value. Storing an integer into an f32 buffer converts it,
`range` bounds share one integer type and a float literal must fit binary32.
The launch packet's math mode is zero by default, which is `MTLMathMode` safe,
and the emitted source sets `fp contract(off)`. Each operation therefore
rounds once, as the oracle does.

A launch runs exactly `count` threads. The launcher passes the count as a
hidden u32 parameter, and each kernel starts with a guard. Fault sites are
numbered in Python's evaluation order. An operation that can raise records
the lowest site in its thread. After that statement the thread stops and
stores `(gid << 4) | code` into a hidden status word with an atomic minimum,
so the lowest faulting thread wins. The host reads the status word before any
copy-back. It raises `ZeroDivisionError`, `ValueError` or `OverflowError`
with CPython's message, and the caller's buffers stay unchanged. The count is
limited to 2**28 so that the key fits.

A module that imports `math` may call `math.sqrt(x)` and `math.exp(x)` in a
kernel (E1d). The operand is converted to binary32, as for `/`; an integer
operand is therefore named as its binary32 value (`-16777217` as
`-16777216.0`, where CPython converts it to binary64). Under safe math
Metal's `sqrt` is not correctly rounded on Apple7 (698,118,622 of the
positive binary32 roots differ), and `precise::sqrt` reads a subnormal
operand as zero (its 8,388,607 wrong roots are exactly the subnormal
operands). `pcc_rt::sqrt_f32` therefore scales a subnormal operand by 2**64
through its bits, takes `precise::sqrt` and corrects the root by whole steps
with an exact integer test; a device sweep checks the result for every
positive binary32. A negative operand raises `ValueError("expected a
nonnegative input, got <x>")`. The exponential is the sequence of
`pcc/kernel_ir/binary32.py`: a two-part reduction by ln 2, a degree-7
polynomial, `1 + r` added with its rounding error kept, and a final scaling
that rounds a subnormal result in integers. The device computes the same
sequence bit for bit on every operand of the math gate. Enumerated in Python
over all 2,239,849,421 binary32 operands with a finite, nonzero result, its
error against `math.exp` is at most 0.7943 binary32 steps for a normal
result and 0.8019 for a subnormal one, and 3,071,043 (0.137%) of the results
differ from `math.exp` rounded to binary32. The unit tests pin both maxima.
A finite operand whose result overflows binary32 (above 88.72283) raises
`OverflowError("math range error")`, as `math.exp` does when binary64
overflows.

The square root's message names its operand. Each failing thread also stores
its fault's operand in a second status word, so the word holds an arbitrary
failing thread's operand. When the lowest failing thread's fault names an
operand, the host launches again with that thread as the last one; the
threads before it did not fail, so it fails alone and the word is its own.

The device's binary32 arithmetic and comparisons read a subnormal operand as
zero and flush a subnormal result to zero, under every math mode (measured
for `+`, `-`, `*`, `/`, `fma` and the comparisons on Apple7 and Apple8;
negation and `fabs` keep the bits). On 2026-12-05 the maintainer chose to
keep Python's binary32 meaning in software. Kernel `+`, `-`, `*` and `/` of
binary32 values, their comparisons with each other and with integers, and
`min()` and `max()` of them lower to `pcc_rt` helpers. A helper uses the
device's own operation where no subnormal can be involved: for `+` and `-`
when an operand is at least 2**-100 in magnitude, for `*` and `/` when both
operands are normal and the device's result is at least 2**-125. Otherwise it
computes the result from the operands' bits in integers and rounds it once,
to nearest even. Comparisons always use the bits. A subnormal literal is
written as its bits. Only a zero divisor raises `ZeroDivisionError`; a
subnormal one does not. Records without a dtype, which the TileLang import
produces, keep the device's own operations.

A buffer parameter is `gpu.ptr_f32`, `gpu.ptr_i32` or `gpu.ptr_u32` and
behaves as `array.array` with type code `'f'`, `'i'` or `'I'`. The launcher
passes each indexed buffer's element count as a hidden u32 parameter. A
negative index counts from the end of its own buffer, and an index outside it
raises `IndexError` ("array index out of range" when loading, "array
assignment index out of range" when storing). A loaded element has the
buffer's type. A store converts an integer or bool into a binary32 element
and a bool into an integer element; an integer of the other integer type is
checked after the index, as `array.__setitem__` checks the index first, and
raises CPython's `OverflowError` ("can't convert negative value to unsigned
int", "signed integer is greater than maximum"). Storing a binary32 value
into an integer buffer, or a literal outside the element type, is refused.

A `gpu.ptr_bf16` buffer holds bfloat16 elements and is read-only: a
kernel that stores into one is refused when it is compiled, and the
validator refuses a bf16 store or a bf16 load that is not converted to
f32 at once. Its element count and index meaning are the other buffers'.
An element reads as the binary32 value whose high half it is, exactly, so
subnormal values, infinities and NaN payloads are kept. The device holds
the element as a `ushort` and moves it to the high half.

The current pointer surface accepts `bytes` and `bytearray` containing f32,
i32, u32 or bf16 values; writes require `bytearray`. A synchronous launch copies buffers into
and out of Metal storage. The same buffer may be passed to multiple read-only
bindings, but any writable alias is rejected: this packet does not yet contain
an alias-preserving buffer table. These are not no-copy tensor handles.

`tests/gpu_hardware/test_gpu_kernel_launch.py` executes these gates: public-CLI
SAXPY/readback against a CPU oracle, writable-alias rejection, invalid arguments
and read-only aliases, real compile/link with subprocess creation denied,
native f32 packing against `ctypes.c_float`, a kernel program importing
`threading`, `gc` and a local module that launches from a worker thread while
the main thread collects, the refusal of a kernel in an imported module,
a device wait during `gc.collect()`, and a loop kernel (`for` forwards,
backwards and nested, `while` with `break`, `continue`, a bound changed in the
body, and a range ending at the i32 maximum) whose 300 rows equal the same
kernel executed as Python. An arithmetic kernel covers true, floor and modulo
division, truncation, exact comparisons from both sides and an unfused
product. Its 300 rows equal the kernel executed as Python with every float
operation rounded to binary32. Five raising kernels give Python's exception
types and messages and leave the buffers unchanged. An operator kernel covers
negation, `abs()`, `min()` and `max()` with NaN and both zeros in either
position, `and`/`or`/`not` with a short-circuited division by zero, and checked
i32/u32 arithmetic; eight integer kernels overflow i32 or u32 in `+`, `-`, `*`,
`//`, negation and `abs()`. A buffer kernel reads and writes f32, i32 and
u32 buffers of six lengths with negative indexes, rounded u32 conversions and
checked cross-type stores; its results equal the kernel executed with
`array.array` buffers. Nine buffer kernels raise `IndexError` or
`OverflowError` with `array`'s messages, including a store whose index and
value both fail, a statement whose load and store both fail, and statements
whose index check is their only operation that can raise. Each binary also verifies its actual
collector identity. This is host-pcc0/self evidence, not M2 lifetime or pcc1
qualification. See [current status](../status.md) for the source identities,
selected-directory results and explicitly unrun/blocked checks.

### L2 tensors and weights

- A tensor is a device buffer handle plus shape, element type and byte range.
  It is the existing `PccBufferHandle` idea with a real device handle behind
  it.
- Weights are file-backed pages wrapped as no-copy device buffers. The wrap
  needs page-aligned ranges, chunking above the device's maximum buffer
  length, and a residency decision per chunk. The first two exist at L0
  (`file_map`, `buffer_wrap_chunks`, `chunk_locate`); placing tensors of a
  real weight format and residency are open.
- Device-visible memory is never inside a managed heap. A relocating collector
  must not be able to move or scan it; this is already the Kernel IR boundary
  rule and it extends to weights.
- Release happens on fence completion, not when a wrapper is collected. The
  external-resource seam in `pcc/gpu_gc/` is the intended owner of that edge.

`gpu.tensor(dtype, data)` and `gpu.zeros(dtype, count)` (E2a) make a
one-dimensional tensor: `count` f32, i32 or u32 elements in a device buffer
from `buffer_create`, registered in the runtime's external-resource registry
(`pcc/runtime/py/freestanding_gc_external_resource.py`, the registry
`pcc/gpu_gc/` drives) with `pcc_metal_device_external_release` as its release
function. The rewrite in `entry.py` turns these calls into the resident
runtime of `gpu_host_launch.py`, which a program gets only when it makes a
tensor. A launch with a tensor argument binds the tensor's own buffer, so
nothing is copied for it; bytes-like arguments of the same launch are copied
as before. The launch takes one registry reference per distinct tensor for
its duration; `release()` and collection drop the tensor's own reference, and
the registry frees the buffer when the last reference is dropped, so a release
during a launch on another thread takes effect when that launch returns. A
launch or `read()` with a released tensor raises `ValueError`. When the kernel
can raise, every tensor it writes is first copied on the device (`copy_sync`,
a blit) and copied back if a thread raises, so tensors keep the
all-or-nothing meaning of buffers; a fault repeated up to the lowest failing
thread restores them before the repetition. The process's device context and
one pipeline per kernel are opened on first use and kept, outside the managed
heap. The generated `_pcc_gpu_host_copy_bytes()` counts the tensor and buffer
bytes copied between host and device (status words and scalar arguments are
not counted); the gates read it.

This differs from the E2 plan in one respect. Launches are synchronous
(`dispatch_sync`), so a launch's fence is its return and the L0 retire record
is not used: the registry reference a launch holds stands in for the fence.
An asynchronous launch must instead retire its references through the record
when its event is reached.

`gpu.map_file(path, chunk_bytes=None)` (E2b) opens the file with `open()`, so
the path has Python's meaning and exceptions, and passes the descriptor to the
device runtime's `mapping_create`. That maps the file read-only and shared and
covers it with M4 no-copy chunks of `chunk_bytes` (by default the device's
largest buffer, in whole pages) that share half a chunk, in whole pages. The
mapping record is one registry entry, released by
`pcc_metal_device_external_release_mapping`, which releases the chunk buffers
and then unmaps the pages. `mapping.tensor(dtype, offset, count)` places the
range with `mapping_locate` and makes a read-only tensor that binds its chunk
at its offset in the chunk; the offset is a multiple of 4, and a range of at
most half a chunk always lies in one chunk. Each such tensor holds its own
reference to the mapping, so the file stays mapped until the mapping object
and every tensor over it are released and no launch uses them. A kernel that
writes a mapped tensor is refused with `TypeError` before anything runs. The
pages are the file's page cache, so a write to the file is what the next read
or launch sees.

### L3 model runtime

One engine interface, two owners:

```text
engine_open(model_path, options) -> engine | status
engine_limits(engine) -> context window, output budget, slots
engine_tokenize(engine, text) -> tokens
engine_detokenize(engine, prev, token) -> bytes
engine_prefill(engine, tokens, max_tokens) -> status
engine_decode(engine, sampling, allowed) -> token | end | status
engine_cancel(engine)          engine_close(engine)
engine_counters(engine) -> sequences, prompt tokens, reused tokens,
                           generated tokens, positions, refusals
engine_identity(engine) -> model digest, tokenizer digest, engine revision
engine_run(engine, tokens, max_tokens, schema) -> trace | status
engine_replay(engine, trace) -> trace | identity mismatch | status
```

- `engine_owner=external-process`: the engine is another program reached over
  loopback. pcc owns nothing below L4.
- `engine_owner=pcc-inprocess` or `pcc-engine-process`: a layer program that
  issues L1 kernels through L0. The first target is one small dense model that
  is token-exact against a CPU oracle. A model family with routed experts,
  SSD streaming or draft-and-verify decoding is a later, separate target.

`pcc_llm/llama2c.py` reads and writes llama2.c's checkpoint layout,
and `pcc_llm/llama2c_oracle.py` holds that oracle (E3): pure Python
that rounds every operation to binary32 in the kernels' order, with the
square root and the exponential of `pcc/kernel_ir/binary32.py`. Its module
docstring states each operation's order. The oracle runs under CPython only:
binary32 belongs to the kernel compiler, and a compiled program imports the
reader without it. `pcc_llm/llama2c_tokenizer.py` is llama2.c's
tokenizer, as `run.c` encodes and decodes (E6). `pcc_llm/engine.py` is
the `pcc-inprocess` engine (E4). In it a status is an exception (`ContextExceeded`, `NoTokenizer`,
`ValueError`) and `end` is `None`.

The engine reports real limits. A route may not declare a context window or
output budget larger than the engine reports.

The engine also decides whether a prompt fits. `engine_prefill` refuses a
prompt whose tokens, with the requested output budget, exceed its context
window. It returns a typed status before it generates, and it never truncates
the prompt. An engine process reports `engine_limits` in its model list and
returns the refusal as an error with the code `context_length_exceeded`, as
OpenAI's API does. A refusal leaves the engine as it was.

The engine keeps the key and value of every position it ran. A prompt runs
from its first position that the cache does not hold, and its last token
always runs. The key and value of a position depend only on the tokens up to
it, so the logits equal those of a run from position 0. A conversation turn
that resends the earlier turns runs only its new tokens. `engine_counters`
reports what the engine has done since it was opened. Its counts are the
evidence that a refusal ran nothing and that a continuation ran only its new
positions. The `pcc-inprocess` engine has kept this cache since pcc-llm
commit e3fe09d.

### L4 inference interface

Harness already has the seam: a provider registered by name whose
`complete(request)` streams chunks through the request and honors its
cancellation. A local route is one more provider, with these rules:

- The route is explicit. A local route never resolves to a cloud model, and a
  missing or stopped engine is a typed `model-unavailable` error.
- Context window and output budget come from the engine. The agent's system
  prompt and tool definitions, the fixed prompt, count against the window. A
  turn whose fixed prompt, conversation and the route's minimum output budget
  do not fit is a typed `context-exceeded` error.
- The count is the engine's, in its own tokens. The provider maps the
  engine's refusal (L3) to `context-exceeded`. It may count earlier with a
  tokenizer the engine reports, but it never estimates in the engine's place.
  Neither the provider nor the agent truncates the prompt, drops tools or
  retries on another route.
- The reasoning switch travels in the form the engine reads.
- Cancellation stops generation; it does not kill a shared engine.

### L5 serving surface (optional)

Loopback OpenAI- and Anthropic-compatible endpoints hosted with pcc-gateway,
so other tools can use a pcc-hosted engine. Harness itself does not need it.
It binds to `127.0.0.1` by default and requires a key when it listens beyond.

### L6 product surface

pcc-gui views for model choice by available memory, download and preparation
progress, engine status and speed. Approval modes and tool cards are Harness
behavior and are not specific to local models.

## 2. Process topology

```text
A  Harness  --loopback HTTP-->  external engine (for example Strata)
B  Harness  [ agent | provider | engine thread | device layer ]   one process
C  Harness  --loopback HTTP-->  engine process built by pcc1
```

A and C use the same client. That makes the OpenAI-compatible loopback
protocol the stable seam: the engine behind it can change from another
vendor's binary to a pcc-built process without changing Harness.

C is the intended home for a large model. A device fault or memory pressure
then ends the engine process, not the user's session, and the engine's
unified-memory footprint is separate from the application's managed heap. B is
appropriate for small models and for tests.

In B and C the device wait must not stall the runtime. A thread blocked in a
device wait must be visible to the collectors as blocked (the wait hooks of
L0, with the runtime's blocking enter/leave), and a virtual-thread carrier
must not be the thread that waits. The synchronous `dispatch_sync` is
therefore a building block for a dedicated engine thread, not an API for
application code on a carrier.

## 3. Ownership labels

Every result manifest for a local-model turn records, and a mismatch between
requested and actual value is an error:

```text
engine_owner      external-process | pcc-inprocess | pcc-engine-process
device_owner      none | pcc-metal-device | <provider>
kernel_source     n/a | pcc-kernel-ir | foreign-msl-asset
host_backend      self
python_libpython  off
fallback_used     false
claim level and gate result
```

`device_owner=pcc-metal-device` names the freestanding device runtime. It is
distinct from the older `pcc-metal` path whose launcher is an Objective-C
bridge, and evidence for one is not evidence for the other.

## 4. What "supports Strata" means

| Seam | Meaning | Layers touched | Needed for a first mode |
|---|---|---|---|
| S1 engine | Use a running Strata server as the engine | L4 | yes |
| S2 server | Offer the same loopback API to other tools | L5 | no |
| S3 packs | Read the same model files | L2, L3 | no |
| S4 kernels | Run its Metal kernels as foreign assets | L0, L1 | no |
| S5 engine design | Expert cache, SSD streaming, drafting | L2, L3 | no |

S1 is a route profile and a lifecycle decision. The profile mirrors the one
Strata ships for the upstream Harness: an OpenAI-completions endpoint on
loopback, the engine's real context window, an output budget that fits after
the agent's own prompt, and the engine's thinking format. The lifecycle
question is whether Harness starts and stops the engine or only connects to
one the user runs; the first mode should only connect.

S4 depends only on L0 and L1. Strata compiles Metal source at run time, which
is the operation `pipeline_create` performs, so its kernels need no
conversion; they need binding records, CPU oracles and license notices.

S3 and S5 are engine work. They are listed so that nobody reads S1 as engine
support.

## 5. Milestones and exit evidence

A milestone is done only with its evidence. Lower evidence never stands in for
higher.

| | Milestone | Exit evidence |
|---|---|---|
| M0 | Owned Metal device runtime, synchronous launch | `tests/gpu_hardware/test_metal_device_runtime.py` under `PCC_GPU_HARDWARE_STRICT=1`: real launches equal a CPU oracle, including the Kernel IR copy source. Host-pcc0, local Apple silicon. Done 2026-11-12. |
| M1 | Launch packet and runner; Kernel IR kernels through the owned device | `tests/gpu_hardware/test_metal_device_packet.py` under `PCC_GPU_HARDWARE_STRICT=1`: the copy kernel, the imported scalar GEMM and two simdgroup GEMM shapes run from their validated launch plans with `device_owner=pcc-metal-device` and equal the CPU reference. Host-pcc0. Done 2026-11-12 for those kernels; the other Kernel IR shapes are not yet run on this path. |
| M1a | Public `@gpu.kernel` / `gpu.launch` through the owned device | `tests/gpu_hardware/test_gpu_kernel_launch.py`: five executed gates, CPU/binary32 references and observed GC0–4 identities; embedded-source binaries run without inspection sidecars. Host-pcc0/self, local Darwin arm64, 2026-11-12. No external host compiler with a verified prebuilt runtime. Not pcc1 or asynchronous lifetime evidence. 2026-12-04 (host-pcc0, local Apple silicon): the loop gate executes in the same file and equals the kernel run as Python; mutants that re-evaluate the stop bound, ignore a negative step's direction or drop `continue` each fail. 2026-12-05 (host-pcc0, local Apple silicon): the arithmetic and raising gates equal the kernels executed as Python with binary32 rounding. Each of 22 mutants fails one of them: fast math, contraction, no count guard, floor or modulo without its adjustment, each of the six exact comparisons made naive, a dropped mirror, a 32-bit widening, floor in place of truncation, the highest site or thread kept, a dropped division, NaN or u32 range check, a zeroed status word, and a status read that is missing or comes after the copy-back. The operator and overflow gates (E1b) equal the kernels executed as Python with typed, checked integers. Each of 15 mutants fails one of them: Metal's min in place of Python's, max keeping the wrong operand, swapped min/max operands, each i32, u32 and u32 multiply range check dropped, wrapping `//`, negation or abs(), an eager `and`, a dropped `not`, negation as subtraction from zero, abs() as a select, swapped overflow messages, and an unchecked `+`. The buffer gates (E1c) equal the kernels executed with `array.array` buffers; each of 12 mutants fails one of them. The math gates (E1d) equal the kernels executed as Python with `pcc/kernel_ir/binary32.py`, bit for bit, over 81,925 square roots and 311,301 exponentials; the raising gate names CPython's exceptions and the first failing thread's operand, and leaves the buffers unchanged; a device sweep finds the root of `pcc_rt::sqrt_f32` correctly rounded for every positive binary32. Each of 20 mutants fails one of them: a subnormal root without its scaling, Metal's `sqrt` uncorrected, the correction removed, reversed, cut to one step or without its quarter step below a power of two, NaN for a negative operand, the operand dropped or taken from the last site, the exponential without its rounding-error term, with a subnormal result by multiplication, without the overflow check, with infinity above the cutoff, without the low clamp or with k truncated, and on the host no relaunch, a relaunch with the same count, the operand read from the key word, a subnormal operand read as zero, and a range error raised as `ValueError`. Three changes are equivalent on Apple7: `precise::sqrt` uncorrected (it is wrong only on subnormal operands, which are scaled first), Metal's `sqrt` corrected, and the exponential's operand left to Metal's implicit conversion. The subnormal gates (2026-12-05, host-pcc0, Apple7) equal IEEE binary32 with gradual underflow: a device sweep of 131,072 operand pairs checks the helpers' `+`, `-`, `*`, `/`, six comparisons, six comparisons with an integer, `min()` and `max()` bit for bit against Python's results, floats rounded to binary32, and finds the device's own `+`, `*`, `/` and `<` wrong on 54,236, 9,492, 49,186 and 10,676 of the pairs (the sweep passes on Apple8 too, with the same counts); a 600-thread kernel launched with subnormal operands, subnormal literals and quotients just above a rounding midpoint equals the kernel executed as Python. Each of 21 mutants fails one of them: the `+` fast path from 2**-126, the device's sum or difference, an exact zero sum that is always positive, a misaligned operand, `*` or `/` without its result check, infinity times a subnormal as NaN, rounding that never rounds up, ties away from zero, the wrong subnormal unit, the division's remainder dropped, a zero divisor tested by value, `<` or `==` by the device, an order that ignores the sign, an integer comparison or `min()` by the device, a subnormal literal written in decimal, and arithmetic or comparisons lowered without a dtype. The resident-tensor gates (E2a, 2026-12-05, host-pcc0, Apple7) run a chain of four launches over device tensors, one reading and writing a tensor through two parameters, and equal the kernels executed as binary32 Python over persistent `array.array` buffers with no byte copied between host and device; a launch mixing a tensor with bytes and a bytearray copies only those; a raising kernel, and a square-root fault repeated up to the lowest failing thread, leave the tensors as they were; an element type mismatch is a `TypeError`. Two releases during a 1.4 s launch on another thread release nothing until the launch returns, then exactly one buffer without failure; a launch or `read()` after release raises `ValueError`; a tensor dropped by its function is released. Each of 17 mutants fails one of them: a launch that takes no reference, a release that is not idempotent, a drop without its poll or its fence, no element type check, no released check at binding, one pipeline slot for every kernel, no backup, a repetition or a fault without the restore, a repetition with the same count, a readback after each launch, an aliased tensor rejected, a status word counted as a copy, a skipped write-back, bytes not copied in, and a device copy of half the bytes. A release function that frees nothing passes them: they see the registry run it, not the device memory returned. `copy_sync` is checked directly in `tests/gpu_hardware/test_metal_device_runtime.py`. The mapped-file gates (E2b, 2026-12-05, host-pcc0, Apple7) map a file read-only with 32 KiB chunks sharing 16 KiB and run a chain of four launches over tensors in it (one at a byte offset that is not a multiple of 16, one that lies only in the second chunk, and an i32 gather index) with no byte copied between host and device; the results equal the kernels executed as binary32 Python over the file's values, a write to the file reaches the next read and launch, and the default chunking maps the file whole. A written mapped tensor, a wrong element type, an unaligned offset, a range past the file or in no chunk, a chunk size that is not whole pages and an empty file are refused; a missing file raises `open()`'s exception. Releasing the mapping, twice, while a tensor over it lives releases nothing and the file stays mapped; the last release unmaps it, and a release during a 1.4 s launch on another thread waits for that launch. A mapping-record gate in `test_metal_device_runtime.py` and a rewrite test in `tests/kernel/test_gpu_host_launch.py` complete the four E2b gates. Each of 20 mutants fails one of them: a binding or read without the tensor's offset, a written view accepted or made writable, a view's offset not located or always in chunk 0, a view that takes no reference, a released mapping that still makes views, a mapping release that is not idempotent or not run when the mapping is dropped, no overlap on the host or in the record, the past-end, alignment, empty-file and chunk-size checks dropped, a release that keeps the pages, a registry release that does nothing, a refused create that leaves the record word, and a private mapping, which does not see the write. A release that keeps the chunk buffers passes them, since they do not observe device memory being returned. |
| M2 | pcc1-native and five-GC handle lifetime on the owned device | The workload from a pcc1-built program plus resource-handle lifetime checks under observed GC0–4; merely selecting a collector or running synchronous copies is insufficient. |
| M3 | Harness local route to an external engine (S1) | One prompt and one tool call through the pcc1-built Harness against a running local server; stopped engine gives `model-unavailable`; no cloud request is made. An engine started with a window smaller than the Harness's fixed prompt gives `context-exceeded`, with nothing truncated and no cloud request. The fixed prompt of the pcc1-built Harness is measured in the engine's tokens and recorded. |
| M4 | Asynchronous fence, no-copy weights, foreign kernel assets (S4) | A fence-ordered release test; one foreign kernel equal to its CPU oracle. Prototype 2026-11-18 (`515280210`, host-pcc0): shared-event fences execute in `tests/gpu_hardware/test_metal_device_runtime.py`, including GPU-side ordering across two queues and an in-band host timeout. 2026-12-04 (host-pcc0, local Apple silicon): a fence-ordered release test executes there — with the GPU held by a host-signaled event, a retire record releases nothing and its bounded drain times out; after the signal it releases a no-copy buffer and unmaps its pages, and the readback equals the CPU oracle; a mutant that ignores the fence fails. The cross-queue ordering gate also runs on two queues of one context; a mutant that commits to the default queue times out. A threaded pcc program with the runtime's blocking hooks completes `gc.collect()` while another thread waits on an unsignaled event (`tests/gpu_hardware/test_gpu_kernel_launch.py`); without the hooks the collection waits until the device wait times out, and a mutant missing the enter hook fails. File-backed weights execute in the same file: a file region is mapped read-only and covered by two overlapping no-copy chunks, a tensor that straddles the chunk stride and one in the second chunk bind at their offsets in their chunks, values written to the file after the mapping reach the device, and the chunks and the mapping are released only after the fence; the readback equals the CPU oracle, and mutants that copy at map time, copy the chunks or ignore the overlap fail. A foreign kernel executes in the same file: Strata's RMSNorm, vendored unchanged and hash-checked, is compiled with safe math, refused unspecialized in band and specialized with and without its weight constant; its inputs come from a file through a no-copy buffer. The eight simdgroup partials of `hy4_flash_rms_part` equal the CPU oracle bit for bit, and every output of both specializations equals the oracle computed with one scale per row, which on this device is the correctly rounded reciprocal square root on every row (the gate allows a neighbouring binary32 value). A separate gate shows safe math reaching the compiler: its divisions are correctly rounded, while the default rounds 79 of 255 differently. Mutants that ignore the constants, drop the unspecialized refusal (the process aborts), ignore the math mode, or replace the oracle's butterfly with a sequential sum each fail. Both exit-evidence items have executed (host-pcc0, local Apple silicon, 2026-12-04); residency control and the tensor layout of a real weight format are M5 work ([#21](https://github.com/ikshengmin/pcc/issues/21)). |
| M5 | One small model in an engine process (topology C) | Token-exact against a CPU oracle. The Harness half (step H of the M5 plan) runs the M3 client and route unchanged against the engine process. The model's window cannot hold an agent turn, so agent turns on a pcc engine are M6's evidence. |
| M6 | A Strata-class model family (S3, S5) | Separate plan, not yet written. Whatever model it chooses, its exit includes the M3 gate against the pcc engine process: one prompt and one tool call through the pcc1-built Harness, on a window that holds the Harness's measured fixed prompt plus the route's minimum output budget. |

M3 does not depend on M1 or M2. It can start as soon as the Harness
translation reaches a working HTTP client.

### M5 plan: the engine half

M5's exit evidence has two halves: an engine whose tokens equal a CPU oracle,
and the Harness reaching that engine through the M3 client (step H). The
second half waits for M3 and a current pcc1. The engine half runs with host pcc0 on a local
Apple-silicon Mac. Each step below is accepted only by an executed device gate
whose result equals its CPU oracle bit for bit, together with mutants that
fail it. Work is tracked in
[#22](https://github.com/ikshengmin/pcc/issues/22).

1. **E1: kernel arithmetic with Python's meaning.** Today `/` on two integers
   lowers to C's truncating division (`n / 2` gives 3 for n = 7). It must be
   true division, done in binary32 on the operands converted to binary32. Add
   `//` and `%` with floor semantics, negation of any expression,
   `and`/`or`/`not`, `float()` and `int()`, `min`, `max` and `abs`, and `i32`
   and `u32` buffers beside `f32`. An integer division by zero must not reach
   the device's undefined behaviour. E1a chose a launch error status, raised
   by the host as `ZeroDivisionError` (see the M1a section). E1a covers `/`,
   `//`, `%`, `float()`, `int()` and exact comparisons. E1b covers negation,
   the logical operators, `min`, `max` and `abs`, and raises `OverflowError`
   for an integer result outside its type. E1c covers i32 and u32 buffers and
   Python's index meaning: a negative index counts from the end and an index
   out of range raises `IndexError`. E1d covers the square root and the
   exponential. `math.sqrt` is added directly only if a device sweep shows that
   safe math rounds it correctly. `math.exp` is a pcc-owned sequence of
   correctly rounded operations, so the oracle can follow it exactly; its
   error against `math.exp` is measured and recorded. The sweep showed that
   Metal's `sqrt` is not correctly rounded, so `math.sqrt` is a corrected pcc
   helper; both functions and the measured error are described in the M1a
   section.
2. **E2: device-resident tensors.** A host buffer object outlives a launch. It
   is allocated on the device or mapped from a file through the M4 no-copy
   chunks. Launches bind it without copying, and reading it back is an
   explicit call. Release follows the fence through the retire record and the
   `pcc/gpu_gc/` external-resource seam, not the wrapper's collection. Gate: a
   chain of kernels over resident tensors equals the oracle with no host copy
   between kernels, and an early release is caught. E2a does this for tensors
   allocated on the device, with synchronous launches whose registry
   references stand in for the retire record (see L2). E2b does it for
   read-only tensors over a file mapped through the M4 no-copy chunks.
3. **E3: a synthetic model and its oracle.** A small dense Llama-style model
   (RMSNorm, rotary embeddings from host tables, attention with a KV cache,
   SwiGLU and greedy argmax) is stored in llama2.c's checkpoint layout. Its
   weights come from a seeded generator, so no download is needed. The oracle
   is pure Python and rounds every operation to binary32 in the kernels'
   order. This step does not depend on E1 or E2.
   E3 is done (2026-12-06): `pcc_llm/llama2c.py` is the reader and
   writer, `pcc_llm/llama2c_oracle.py` the oracle (split out in E4),
   and `tests/local_model/test_llama2c_oracle.py` is their gate. The step has no device part, so the gate runs on the host under
   CPython; E4 runs the same operations as kernels against this oracle. The
   model has dimension 48, a hidden size of 128, two layers, six query heads
   sharing two key heads, a vocabulary of 96 and a context of 32. Its
   classifier has its own weights: with the shared embedding the seeded model
   repeats its input token. The gate checks the layout against an independent
   walk of `run.c`'s `memory_map_weights`, including the `stories15M` header,
   and each operation bit for bit on inputs where another order, a fused
   multiply-add or `math.exp` rounds differently. It also runs the generation
   for a fixed prompt against an independent binary64 forward pass written as
   `run.c` computes it. The largest logit difference is 5.9e-7. The smallest
   gap between the chosen logit and the next is 0.0075, so both pick the same
   tokens. Each of 22 mutants fails the gate:
   - a matrix row rounded once or fused;
   - RMSNorm without its epsilon, with 1e-6, or scaling the weight first;
   - the softmax with `math.exp` or without its shift;
   - the last largest logit taken;
   - SwiGLU's gate as a division;
   - a rotation with the wrong sign, that spares the last key pair, or with
     its frequencies reversed;
   - a key head taken modulo, an unscaled score, or attention that skips
     position 0;
   - a dropped residual, or keys not stored in the cache;
   - a cosine table stored as the sine;
   - wk and wv swapped in the layout;
   - a classifier that is always shared;
   - a token chosen one position early, or a BOS that does not stop the
     generation.

   A program compiled by host pcc0 that imported `pcc.local_model` linked,
   but raised `ModuleNotFoundError` for it when it ran. E4 started with that
   failure.
4. **E4: the engine.** A pcc-compiled program implements the L3 interface
   (`engine_open` to `engine_close`) over the E1 and E2 kernels, labeled
   `engine_owner=pcc-inprocess`. Gate: for a fixed prompt, every logit and
   every generated token equals the oracle, and the engine reports its real
   context window.
   E4 is done (2026-12-06): `pcc_llm/engine.py` is the engine and
   `tests/gpu_hardware/test_local_model_engine.py` its gate. Nine kernels
   (an embedding row, RMSNorm, matrix rows, the rotation, scores, the
   softmax, attention, the residual add and SwiGLU) run with one thread per
   output element; a sum a thread needs runs in that thread in index order.
   The weights are read-only tensors over the mapped checkpoint (E2b), the
   activations and the KV cache are device tensors (E2a), only the logits
   are read back, and the host takes their first largest index. Two compiler
   changes came first:
   - E4 originally admitted `pcc.local_model` from the compiler tree. The
     standalone `pcc_llm` package now uses ordinary package discovery and
     per-module cache keys. Both compiler exceptions have been retired.
   - Every module of a multi-module compile that defines a kernel is lowered,
     not only the entry (M1a above).

   The oracle moved to `llama2c_oracle.py`: it uses the kernel compiler's
   binary32 helpers, which a compiled program does not import. The gate
   compiles one program with host pcc0 and runs it on the device. Every
   logit row, as the bytes the device wrote, and every returned token equal
   the oracle's:
   - the E3 model filling its window of 32 (prompt [1, 17, 42, 5], 28
     tokens, 31 rows), then a second prompt on the same engine from
     position 0;
   - a model whose classifier shares the embedding;
   - a seed whose second generated token is BOS, which ends the sequence
     before its budget;
   - the E3 model with two classifier rows made equal, where the first
     index is chosen.

   The engine reports a window of 32, an output budget of 31 and one slot.
   It refuses a prompt that does not fit before running anything, has no
   tokenizer, stops after a cancel and refuses use after close. Each of 26
   mutants of the engine fails the gate:
   - a matrix row summed in reverse;
   - RMSNorm scaling the weight first, without its epsilon, or dividing by
     the size through a reciprocal;
   - a rotation with the wrong sign, that spares the last key pair, that
     takes its frequency across heads, or that rotates the key stored at
     position 0;
   - an unscaled score or a key head taken modulo;
   - the softmax without its shift, or multiplying by the reciprocal of its
     sum;
   - attention that skips the last position;
   - SwiGLU's gate as one division;
   - a dropped feed-forward residual, values stored at position 0, or an
     embedding row off by one;
   - the last largest logit taken, a BOS that does not end the sequence, a
     budget one over the window, a second prefill that keeps the position,
     or a classifier never shared;
   - a cancel that keeps generating, a closed engine not refused, a window
     reported one short, or the last returned token run.

   Not covered: pcc1 (M2) and speed (E5).
   A tensor or mapping worked only in the module that made it; since E5,
   one GPU host module serves the whole program (M1a above).
5. **E5: parallel kernels.** Add two- and three-dimensional thread ids,
   threadgroup memory, barriers and SIMD-group shuffles, with fixed reduction
   orders that the oracle follows. Gate: E4's equality still holds. Tokens per
   second are recorded but have no target.
   E5 is done (2026-12-06). A kernel that reads a group position, declares
   shared memory with `gpu.shared`, waits at `gpu.barrier()` or calls
   `gpu.shuffle_xor` or `gpu.shuffle_down` runs in groups:
   `gpu.launch(..., count=..., group=...)` takes one to three dimensions for
   each, and `thread_id_*`, `local_id_*`, `group_id_*` and `lane_id()` give
   a thread's positions. The `pcc/gpu.py` docstring states the limits and the
   Python meaning the device follows. The groups run in index order. A
   group's barriers and shuffles divide it into phases, and each phase runs
   thread by thread. A launch raises the exception of the first thread to
   raise in that order.

   `llama2c_oracle.py` gained a second order, `LANES`: lane `l` of 32 adds
   the terms at `l`, `l + 32`, ... from 0.0, and `gpu.shuffle_xor` with
   masks 16, 8, 4, 2 and 1 combines the lanes. A softmax's largest value
   uses the same lanes and masks, each lane starting from the first value.
   The engine's matrix rows, RMSNorm and attention use it. Attention is
   one kernel with one group per head: barriers order the scores, the
   softmax and the weighted sum. Each score's dot product and each output
   element's weighted sum stay in one thread in index order. The other
   kernels are unchanged. The E4 gate now
   compares with the `LANES` oracle and passes unchanged otherwise. For its
   prompts the tokens equal the sequential oracle's, and each logit row
   differs from it by at most 6e-7.

   New gates:
   - `tests/kernel/test_gpu_group_kernels.py`: lowering, limits and
     refusals on the host.
   - `tests/gpu_hardware/test_gpu_group_kernels.py`: kernels on the device
     against a Python model of the phase order. They cover positions,
     shared memory across barriers, both shuffles, row sums and faults.
   - The `LANES` tests in `tests/local_model/test_llama2c_oracle.py`.

   Each of 32 mutants of the engine fails the gate. They are E4's mutants
   that still apply, plus a missing or reversed butterfly mask, a
   `shuffle_down` in place of `shuffle_xor`, lanes in another order, and a
   softmax maximum that starts from 0.0 or is not combined across lanes.
   One planned mutant, lane `31 - l`, is equivalent: it is `l ^ 31`, which
   maps the butterfly to itself, and binary32 addition commutes. A perfect
   shuffle of the lanes replaced it.

   Speed, measured locally on t-liuhuan (M1 Pro). Each run counts positions
   per second over prefill and decode, as five alternating E4/E5 pairs, with
   no control arm. Medians:
   - E3 model, 31 positions: 52.0 with E4, 57.4 with E5;
   - stories15M's shape with synthetic weights, 63 positions: 7.63 with
     E4, 8.40 with E5.

   E5 is faster in every pair. I have not profiled where a position's time
   goes.
6. **E6: a real small model.** Done 2026-12-07, host pcc0, t-liuhuan (M1
   Pro, Apple7). The maintainer approved the download.
   `scripts/llama2c_models.py` fetches `stories15M.bin`
   (karpathy/tinyllamas@0bd21da) and `tokenizer.bin` (karpathy/llama2.c@350e04f)
   into `$PCC_LLAMA2C_MODELS` (default `~/.cache/pcc/models/llama2c`). It keeps
   a file only when its size and SHA-256 match the pin. Selecting the
   `models` tests in `pcc-llm` requires both files.

   - Tokenizer: `llama2c_tokenizer` is `run.c`'s `encode` and `decode` at that
     commit. `engine_open` takes `tokenizer_path`, `engine_tokenize` gives
     `encode(text, bos=1, eos=0)`, and `engine_detokenize` gives `decode`.
   - Tokenizer gate (`tests/local_model/test_llama2c_tokenizer.py`): each rule
     is checked on a small vocabulary. On the real file, the ids equal those
     llama2.c's `test.c` takes from sentencepiece. Ten mutants each fail it.
   - Device gate (`tests/gpu_hardware/test_local_model_stories15m.py`): a host
     pcc0 program tokenizes "Once upon a time" (`1 9038 2501 263 931`) and
     generates 20 tokens greedily. Every token and all 24 logit rows equal the
     `LANES` oracle bit for bit. The decoded text equals the oracle's: "Once
     upon a time, there was a little girl named Lily. She loved to play
     outside in the sunshine". A detokenize mutant fails the gate.
   - Speed: the CPython oracle takes about 5.5 s per position at this size,
     and the gate takes about 3 minutes.
   - Order check: the `SEQUENTIAL` oracle gives the same 20 tokens. Its logits
     differ from `LANES` by at most 3.6e-5, and the smallest top-1 margin is
     0.27.
   - Compiler defect found here: a method call on a receiver whose type the
     compile does not know is bound by its name. `encode`, `join`, `upper` and
     the other `str` method names take the `str` helpers, and in a one-module
     `--python-library` compile, `decode` takes another class's method. The
     engine therefore calls the tokenizer through the module functions
     `encode_text` and `decode_token`. The compiler now tests such a
     receiver's run-time type before a `str`/`bytes` helper, and looks an
     imported class's method up on its receiver
     (`tests/python/test_dyn_str_method_receiver_guard.py`); the module
     functions remain correct and stay.
7. **H: the Harness half.** After E6 and M3, the E6 engine runs as an engine
   process (topology C). It serves the M3 protocol on loopback and reports
   `engine_limits` (L3). The pcc1-built Harness reaches it through the M3
   client and route, unchanged. The gate needs all four:
   - The route reports the engine's context window and output budget, and a
     route profile that declares larger values is refused.
   - An agent turn is refused with `context-exceeded`. The engine's
     `engine_counters` show one refusal, no sequence and no position run. The
     refusal comes from the engine, not from an estimate in the route. The
     256-token window of `stories15M` cannot hold the Harness's fixed prompt.
   - A provider request with greedy sampling and a short user message, without
     the agent prompt, streams text whose tokens equal the oracle's for the
     same prompt. A model without a chat template, like `stories15M`, gets the
     message text after BOS, and the oracle is given the same tokens.
   - A stopped engine is `model-unavailable`, and no cloud request is made.

   Agent turns on a pcc engine need a window that holds the fixed prompt.
   That is M6's evidence.

Out of scope for E1–E6: the Harness half (H) and loopback serving (M3), pcc1
evidence (M2), quantized weights and performance targets.

### Engine plan

The plan serves the offline agent: the Harness reaches a pcc engine through
its route and, on a model that writes code, works without a cloud request.
The main line is B4, which connects the engine to the Harness, and B5, a
model that writes code. B6 is an experiment for a model whose window cannot
hold the Harness's fixed prompt. It is decided after B4 and B5.

The steps are separate work units. Each names its owner, its state and its
gate. A step is done only with its gate. Record each result in its step, with
the repository, branch, commit, host and compiler. To take a step:

- Read this section, the pcc-llm README and the module docstrings of
  `pcc_llm/engine.py` and `pcc_llm/grammar.py`.
- Work in a linked worktree on a named branch.
- Compile with the PCC revision that the pcc-llm README pins.
- Hold the performance lock for every Metal or model run. On a 16 GB Apple
  M1 Pro, a cold engine compile takes about 180 s and a warm one about
  40 s. The peak resident memory is about 3.1 GB.

The steps:

1. **B1: prefix reuse and counters.** Owner: pcc-llm. Done 2026-12-17 in
   pcc-llm commit e3fe09d (branch `engine-counters`), host pcc0, PCC
   0dba50e0f, Apple M1 Pro. L3 describes the cache and `engine_counters`.
   The synthetic gate covers a continuation, a divergence after two
   tokens, the last prompt token, a refusal and a cancel. Every logit row
   equals the oracle's run from position 0, and each step's counters are
   checked. Each of six mutants fails the gate: no reuse, no last-token
   rule, a refusal or a cancel that clears the cache, a stale cache tail and
   an uncounted refusal.
2. **B2: constrained decoding.** Owner: pcc-llm. Done 2026-12-17 in pcc-llm
   commit 8b59fed (branch `constrained-decoding`), same host and
   compiler.
   - `engine_decode(engine, sampling, allowed)` takes the first largest
     logit among the allowed tokens. An empty set or an unknown token is
     refused before anything runs.
   - `pcc_llm/grammar.py` compiles a JSON-schema subset into a byte
     automaton. The subset is objects with every property required in
     order, arrays, strings with `maxLength`, integers with an optional
     range, booleans and string enums. A token is allowed when its decoded
     bytes keep the automaton live.
   - `engine_grammar` and `engine_decode_value` run one value and end the
     sequence when it is complete.
   - Gates: host tests check accepted and refused texts against `json.loads`
     and an independent schema check, plus random token walks. The synthetic
     Metal gate covers allowed sets, ties, BOS and refusals. On `stories15M`,
     a value continued from the story equals the oracle's masked choices and
     rows, and parses as a value of the schema. Each of eight mutants fails
     a gate:
     - a set that is ignored;
     - a tie that goes to the last token;
     - a set that is checked after the pending token runs;
     - a complete value that does not end the sequence;
     - a token accepted without checking its last byte;
     - a value that is never complete;
     - a leading space kept after BOS;
     - a surrogate accepted in a string.
   - Not covered: tokenizers other than llama2.c's. The grammar needs only
     each token's bytes, so B5 supplies those for its tokenizer.
3. **B3: model identity.** Owner: pcc-llm. Done 2026-12-17 in pcc-llm
   commit a882756 (branch `engine-identity`), host pcc0, PCC 0dba50e0f,
   Apple M1 Pro.
   - `engine_identity(engine)` reports the SHA-256 of the checkpoint and
     of the tokenizer file, computed at open, and the engine revision
     `pcc-llm-engine-1`. The revision covers the arithmetic, the decoding
     rules and the grammar. A change that can change a returned token takes
     the next revision.
   - `engine_run(engine, tokens, max_tokens, schema)` records one greedy
     call as a trace: the identity, the prompt, the budget, the schema and
     the returned tokens.
   - `pcc_llm/trace.py` writes a trace as one canonical line of JSON and
     reads back only that line. The trace id is the SHA-256 of the line, so
     a result can name the call and the engine it came from.
   - `engine_replay` refuses a trace of another identity with
     `IdentityMismatch`, which names the field, before anything runs. On the
     same identity, the replay returns the same trace whatever the cache
     holds.
   - The pcc-compiled `hashlib` and `json` give the same digests and text as
     CPython. No compiler gap was found.
   - Gates:
     - Host tests check digests against `hashlib`, the trace text against a
       line written by hand, the id against every field, and the refusal of
       non-canonical text.
     - The synthetic Metal gate checks a trace and its replay. It refuses a
       checkpoint that differs in one classifier row and a trace with
       another revision.
     - On `stories15M`, the identity equals the pinned file digests. A new
       engine replays the parsed constrained-value trace from an empty
       cache with the same id. An engine without the tokenizer refuses it.
     - The value tokens are pinned for `pcc-llm-engine-1`, so a change of
       tokens without a new revision fails.
   - Each of seven mutants fails a gate:
     - an identity without the tokenizer;
     - a replay without the identity check;
     - a replay without the schema;
     - a digest of the first chunk only;
     - an unchecked revision;
     - reordered trace keys;
     - accepted non-canonical text.
4. **B4: the engine process.** Main line, next. This is step H above.
   Owner: pcc-llm, with pcc-gateway for HTTP and harness for the route. The
   refusal check of H reads `engine_counters`. In addition, a request with
   OpenAI's `response_format` of type `json_schema` decodes with B2. A
   schema outside the subset is a typed error, never unconstrained output.
   Each response names the engine identity (B3). B4 has three units:
   - **U1, the protocol.** Done 2026-12-17 in pcc-llm commit b1bd899,
     host pcc0, PCC 0dba50e0f, Apple M1 Pro.
     - `pcc_llm/chat.py` holds the subset of OpenAI's chat completions that
       the engine serves, without the HTTP server.
     - `GET /v1/models` reports the window, the output budget and the
       identity.
     - `POST /v1/chat/completions` streams server-sent events. Every chunk
       carries the identity fingerprint as `system_fingerprint`. The finish
       reason is `stop` or `length`, and usage is reported on request.
     - A field or value that the engine cannot honor is refused as
       `unsupported` and never ignored. Sampling is greedy only.
     - A prompt and budget that do not fit the window are
       `context_length_exceeded`. The engine decides this, counts it as a
       refusal and runs no position.
     - A llama2.c model has no chat template. Its prompt is the request's
       text joined by blank lines, so one user message is its text alone.
     - `pcc_llm/chat_engine.py` refuses before anything is sent, streams
       token by token, and cancels the sequence when the caller stops.
     - Gate: on `stories15M`, six requests are answered in a pcc-compiled
       program, and every byte equals the answer written for the oracle's
       tokens. The requests are a stream, a cancelled stream, an agent
       request that does not fit, a temperature of 0.7, and a full window
       without a budget. Each request's counters are checked.
     - The Harness's own SSE decoder, in CPython at harness 13625a3, reads
       the events split at random points. It gets the text, the finish
       reason and the usage.
     - Each of nine mutants fails a gate.
     - Not yet served: `response_format`, which U1 refuses as
       `unsupported`. Its unit is still to come.
   - **U2, the engine process.** Owner: pcc-llm, with pcc-gateway. Open.
     - A pcc-compiled program serves U1 on `127.0.0.1` with pcc-gateway's
       `GatewayServer`.
     - The engine runs on a thread that is not a virtual-thread carrier,
       and its device waits use L0's blocking hooks.
     - A client that disconnects cancels its stream.
     - Gate: a client over loopback gets U1's bytes, and a second request
       during a stream is refused, since the engine has one slot.
     - Blocked by pcc (host pcc0 at `main` b466088c, pcc-gateway
       dd6d4c4, Darwin arm64, 2026-12-18). A server on one
       carrier streamed a generator whose items an OS thread hands over
       through a `threading.Event`, while a second client asked for a
       health route. A handler that parks with `sleep_current` leaves the
       carrier free, and the health answer takes 11 ms. One fault remains:
       - Calling a generator whose body parks gives `None`, so the
         streamed response sends nothing, not even its status line.
     - pcc commit e380ad47 recorded it as a strict expected failure, with
       a second fault: `Event.wait()` through an attribute
       (`feed.ready.wait()`) or through `self` in a method held the
       carrier. That one is fixed: a call of `threading.Event()` now has
       the type its annotation names, so a field assigned one parks on
       `wait()`. In the same experiment the health answer during a
       handler's attribute Event wait took 11 ms instead of 940 ms.
     - pcc now parks inside a generator's resumption, and the consumer sees a
       park distinctly from a yielded value. pcc-gateway reads a streamed body
       with `next()` on a dynamic iterator: a method that does not park for
       another reason has to write `pcc.virtual_thread.call(next, iterator)`.
   - **U3, the Harness route.** Owner: harness, in the handwritten
     `model_runtime`. The route is in harness commit 6dbb847 and its
     transport in dc55c36. Both use the gateway client below.
     - `LocalEngineProvider` accepts only `http` on a loopback host. It
       reads `/v1/models` for the window, the budget and the identity, and
       it refuses a response from another engine.
     - The engine's `context_length_exceeded` becomes `context-exceeded`.
       A refused or lost connection becomes `model-unavailable`, and so
       does a model that the engine does not serve.
     - Failures never resolve to another route. Cancellation closes the
       stream, which ends the engine's sequence.
     - Host gate, CPython 3.15: a loopback test server is labeled as one.
       It replays the bytes that U1's gate recorded for the same requests,
       and every answer is checked.
     - Consumer check: U1's `parse_chat` accepts the Harness's requests.
       This includes an agent turn with a tool round. The story request
       and the agent request give U1's gate prompts and budgets.
     - Each of eight mutants fails the host gate. Among them are a cloud
       fallback, an unmapped refusal and a stream left open on cancel.
     - The transport is pcc-gateway's `Http1Client` (commit dd6d4c4). It
       sends one request per connection to a numeric address on the
       platform sockets and streams the body
       through the reverse proxy's HTTP/1 codec. A refused, lost or cut
       connection raises `HttpClientUnavailable`, and cancellation is
       checked between 50 ms waits. Its native gate compiles it with host
       pcc0 and checks a stream, a 400 body, a refused port, a cut stream
       and cancellation. The Harness's `GatewayEngineTransport` maps these
       to the provider's transport errors.
     - The compiler fault is fixed on pcc `main` (b466088c). A local
       assigned a `dict` on one path and `None` on another shares one
       object slot. The read after the join kept the last arm's type, and
       `isinstance` folded to a constant from it. A read after a join whose
       reaching values differ in kind is now dynamic. Commit b36553da
       adds regression tests for if, try and loop joins in both arm
       orders. It also repairs the
       optional managed-local test, which fails on `main` since the read
       became dynamic.
     - Native gate (host pcc0 at pcc b466088c, Darwin arm64, 2026-12-18):
       the route and the gateway client compile together and run against a
       loopback replay server. A story gives the recorded text, usage and
       identity. An agent request that does not fit gives
       `context-exceeded` with the engine's message, and a temperature of
       0.7 gives `engine-refused`. A cut stream and a stopped engine give
       `model-unavailable`. A cancelled stream raises the cancellation
       after the text read before it. The host tests check the same
       mappings on CPython. Each of eight client and transport mutants
       fails a host test.
     - The Harness does not yet declare pcc-gateway as a dependency. It
       waits for a gateway release that carries the client.
     - Not yet run: pcc1.
     - Gate still to come: the four checks of step H against U2.
5. **B5: a DeepSeek-Coder model.** Main line. Owner: pcc-llm, and pcc for bf16.
   Open.
   - The first target is `deepseek-coder-1.3b-instruct`
     (`LlamaForCausalLM`): 24 layers, width 2048, 16 heads with no grouped
     keys, a vocabulary of 32256 and a window of 16384. Its RoPE theta is
     100000 with linear scaling by 4. Its weights are bf16 with an untied
     classifier.
   - pcc reads bf16 since commit 13d74280. A
     `gpu.ptr_bf16` buffer is read-only, and each element reads as the
     binary32 value whose high half it is. `gpu.tensor(gpu.bf16, data)` and
     a mapped file's `tensor(gpu.bf16, offset, count)` at an even offset hold
     the weights as they are, with no f32 copy.
     - Gate (host pcc0, local Apple silicon, 2026-12-18): every one of the
       65536 bf16 values, NaN payloads included, reads bit for bit.
       Arithmetic over bf16 elements from bytes, a tensor and a file mapped
       at offset 6 equals the kernel executed as binary32 Python, with
       `array.array`'s index meaning, and the mapped launches copy nothing.
       A wrong element type, an odd offset or byte count and an index out of
       range are refused as for the other element types.
     - Each of nine mutants fails a gate: the low half, an f16 or integer
       reading, a canonicalized NaN, a dropped mapping offset, four-byte
       elements on the host or in the launcher, and a store accepted by the
       frontend or by the validator.
     - Kernels do not write bf16, so the KV cache stays f32.
     - Not yet run: pcc1, other platforms.
   - pcc-llm adds a safetensors reader with no-copy mapping. It computes the
     RoPE tables at open, rounded as the oracle rounds them, and it handles
     the untied classifier.
   - The tokenizer is the byte-level BPE of `tokenizer.json`, with the
     instruct chat template. Its ids are checked against the reference
     tokenizer, labeled as an external reference.
   - The CPython oracle takes minutes per position at this size. Checkpoints
     of the same architecture with fewer layers and smaller widths stay bit
     exact with the `LANES` oracle. On the full model, the top-1 tokens and
     a logit tolerance are checked against a labeled float32 external
     reference.
   - On a 16 GB machine, bf16 weights take about 2.7 GB (5.4 GB as f32) and
     the f32 KV cache takes 393 KB per position. The window of 4096
     positions set for f32 weights is to be measured again with bf16
     weights.
   - Gate: a prompt is tokenized, prefilled and decoded into a constrained
     tool call, and the speed is recorded.
   - Its window cannot hold the upstream Harness's fixed prompt of about 29K
     tokens. Agent turns on it need M6's window or the experiment of B6.
   - DeepSeek's mixture-of-experts models (V2, V3, R1) are out of scope; see
     S5.
6. **B6: bounded calls in the agent.** Experiment. Owner: harness, in the
   handwritten agent, never `harness._translated`. Not started. Start it
   only after B4 and B5, and only if B5's model completes small coding tasks
   within its window.
   - The idea: the agent keeps long context in its own process and asks the
     model many bounded questions, each with its own context, result schema
     and budget.
   - `infer(task, views, schema, budget)` runs in a private conversation and
     cannot see the caller's.
   - It reads its views as content-addressed text with their digests.
   - It returns a value of the schema, decoded with B2 on a local route.
   - It shares one budget of calls, tokens and depth with the calls it
     makes. The engine's counters settle the budget.
   - Its trace (B3) is referenced by id from the caller's conversation.
   - A call over a long input keeps the input outside the model. The root
     model writes Python that a separate worker process runs without network
     access. The Python reads slices of the input, searches it and makes
     bounded calls. The first value it finishes with is the result.
   - Gate: with a deterministic test provider, labeled as one, an input far
     larger than the window is answered exactly, and no request exceeds the
     window. The gate is then repeated with a local model.

## 6. Open points

- Not decided: whether bounded calls (B6) let a model whose window cannot
  hold the Harness's fixed prompt do agent work, or whether agent turns need
  M6's window. B6 is decided after B4 and B5.

- Decided by the maintainer on 2026-11-23 (approving Claude's recommendation):
  the operating system's Metal framework, called in-process through the
  Objective-C runtime (`newLibraryWithSource:` / `newLibraryWithData:`), is
  an accepted platform boundary under the pcc1 ownership contract; Apple's
  GPU instruction set is undocumented and the driver performs the final
  compile even for a precompiled library. Xcode tooling (`xcrun metal`,
  `metallib`, `xcrun clang` for Objective-C) is not part of that boundary and
  stays a labeled reference route. The MSL must be generated by pcc, and
  results name the OS shader compiler and record the macOS build.
- Completion no longer needs an Objective-C block: shared events give both a
  non-blocking read and a blocking wait. Which thread waits, and how a waiting
  engine thread hands results to virtual threads, is not designed.
- pcc-gui's window and render bridge is still Objective-C built by an external
  compiler. Replacing it needs runtime class creation for delegates, which the
  device runtime does not exercise.
- No pcc1 built from current source was available when M0 was executed, so
  M0 has no pcc1 evidence of any kind.
- Decided by the maintainer on 2026-12-05 (raised with E1d): the device's
  binary32 arithmetic and comparisons flush subnormals on Apple7 and Apple8
  under every math mode, and kernels keep Python's binary32 meaning with
  subnormals handled in software, not flush-to-zero semantics with a
  flushing oracle ([#22](https://github.com/ikshengmin/pcc/issues/22)). The
  M1a section describes the helpers. Their cost per operation has not been
  measured.
- Maintainer direction of 2026-12-06, translated: fill the design gap between
  M5's small models and the Harness's prompt on the basis of the existing
  milestones. The result is the fit rule in L3 and L4, the `context-exceeded`
  check in M3, step H of the M5 plan and the M6 exit item. M6 itself is not
  designed. Two facts are not checked: whether Strata reports its window or
  refuses an over-long prompt with a typed error, and how many tokens the
  fixed prompt of the pcc Harness port takes. Strata's profile records about
  29K tokens for the upstream Harness.
