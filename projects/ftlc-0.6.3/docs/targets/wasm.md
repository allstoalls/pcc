# WebAssembly (WASI)

Experimental: `wasm64-wasi` (64-bit memory) and `wasm32-wasi` (32-bit memory), WASI preview 1.

The release's `ftlc-wasm64-wasi.wasm` and `ftlc-wasm32-wasi.wasm` are FTLC itself as a module: each runs in a WASI
engine and compiles to a module of its own target, on one thread. With Wasmtime:

```sh
wasmtime run --dir . ftlc-wasm32-wasi.wasm hello.c -o hello.wasm
wasmtime run hello.wasm
```

A compiler that runs on Linux and writes modules is [built from source](../build.md).

- Output: one `.wasm` module.
- No processes, pipes or sockets: using one is a compile error. No threads: `pthread_create` returns `EAGAIN` and
  `std::thread` throws `std::system_error`; `std::async` without a launch policy runs the task.
- The engine needs simd128 (wasm64 also memory64); `-O3` uses tail calls; `longjmp` needs exception handling.
- `long double` has `double`'s precision in 16 bytes. On wasm32, `long`, `size_t` and `intptr_t` are 8 bytes, pointers 4.
- `-Wl,--max-memory=N` sets the module's memory maximum (a multiple of 64 KiB; at most 4 GiB on wasm32): past it
  `malloc` returns NULL.
- No `-S`, `ftlc run` or `--diff-opt`; `-g` writes no debug information.
- No [shared libraries](../shared-libraries.md): `dlopen` returns null.
