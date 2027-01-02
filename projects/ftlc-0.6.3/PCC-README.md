# FTLC 0.6.3

PCC uses [FTLC](https://github.com/rysana-os/ftlc/tree/3a914e2e60a86c6627d2d1d6909faa0cd95097d5)
as a C++23 source target and a reference for compiler design. Python programs,
their native packages and the self-hosting compiler remain the primary workloads.

The [source lock](pcc-source-lock.json) covers the upstream Git blobs, including
all of `src/` with the CUDA compiler in `src/cuda`, [LICENSE](LICENSE) and the
TypeScript compiler in `ts/` with [its notices](ts/NOTICE.md).
The pinning tool omits the agent guide because its name also selects
instructions on case-insensitive filesystems, and the upstream Git attributes.
Keep build outputs outside this tree.

Follow the [upstream build](docs/build.md) in dependency order. Compile
`src/tools/mkembed.cpp`, generate the target runtime, compile and run
`src/tools/mkimage.cpp`, then compile `src/unity.cpp` and use the result on
programs from `src/tools/train/`. Track host pcc0 and native pcc1 separately
in [#324](https://github.com/allstoalls/pcc/issues/324). A reference build
with FTLC itself only checks the inputs and expected output.
