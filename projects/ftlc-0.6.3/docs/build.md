# Build from source

With an installed `ftlc` on x86-64 Linux, from the release's top directory (on another machine see
[other targets](#other-targets)):

```sh
flags="-std=c++23 -O3 -Wall -Wextra -Wno-unused-parameter"
mkdir -p build/gen
ftlc -std=c++23 -O3 src/tools/mkembed.cpp -o build/mkembed && build/mkembed src build/gen
ftlc -std=c++23 -O3 -Isrc -Ibuild/gen src/tools/mkimage.cpp -o build/mkimage
build/mkimage build/gen/libimage.bin build/gen/libimage_embed.cpp
ftlc $flags -Isrc -Ibuild/gen src/unity.cpp -static -o build/stage1
```

`build/stage1` is a working compiler. The published binary also carries a cache of precompiled runtime code,
recorded by compiling the programs in `src/tools/train`, and is built twice:

```sh
top=$PWD; mkdir -p build/rtmemo && n=0
for f in src/tools/train/*.c src/tools/train/*.cpp; do for o in -O0 -O3; do n=$((n+1)); mkdir -p build/rtmemo/$n
  (cd build/rtmemo && FTLC_RTMEMO_RECORD="$PWD/$n" FTLC_NOCACHE=1 "$top/build/stage1" $o "$top/$f" -o /dev/null); done; done
build/mkembed --rtmemo build/rtmemo build/gen
memo=-DFTLC_RTMEMO_IMAGE=$(sha256sum build/gen/rtmemo.inc | cut -c1-64)
build/stage1 $flags $memo -Isrc -Ibuild/gen src/unity.cpp -static -o build/stage2
build/stage2 $flags $memo -Isrc -Ibuild/gen src/unity.cpp -static -o build/stage3 && cmp build/stage2 build/stage3
```

`build/stage2` is `ftlc-x64-linux`; its SHA-256 matches `checksums.txt`. Without an `ftlc`, build the first
compiler with GCC 14 or later: `g++ -std=c++23 -O0 -w -Isrc -Ibuild/gen src/unity.cpp -static -o build/stage0`
(and `mkembed`, `mkimage` with g++ the same way), then use `build/stage0` for stage 1.

## Other targets

Targets: `x64-linux`, `a64-linux`, `a64-macos`, `x64-windows`, `wasm64-wasi`, `wasm32-wasi`. For example
`a64-linux`:

```sh
defines="-DFTL_ARCH_A64 -DFTL_OS_LINUX"; target=a64-linux; gen=build/gen/$target
build/mkembed src $gen $target
build/stage2 -std=c++23 -O3 $defines -Isrc -I$gen src/tools/mkimage.cpp -o build/mkimage-$target
build/mkimage-$target $gen/libimage.bin $gen/libimage_embed.cpp
build/stage2 $flags $defines -Isrc -I$gen src/unity.cpp -static -o build/cross-$target   # a cross compiler
mkdir -p build/$target
build/cross-$target $flags $defines -fsigned-char -Isrc -I$gen src/unity.cpp -o build/$target/ftlc   # runs there
```

On an arm64 machine, build for that target from the start: use the installed `ftlc` in place of `build/stage2`, and the
last command is not needed: `build/cross-$target` runs there. On arm64 Linux give `-fsigned-char` to every one of these
commands, also to the one that builds `mkembed`; on macOS leave out `-static`.

`-fsigned-char` is needed for a compiler that runs on arm64 Linux: `build/a64-linux/ftlc` is `ftlc-a64-linux` of
`checksums.txt`. With `target=a64-macos` (`-DFTL_ARCH_A64 -DFTL_OS_MACOS`, no `-fsigned-char`),
`build/a64-macos/ftlc` is `ftlc-a64-macos` of `checksums.txt`. The other cross compilers take
`-DFTL_ARCH_X64 -DFTL_OS_WINDOWS` (`x64-windows`), `-DFTL_ARCH_WASM64 -DFTL_OS_WASI` (`wasm64-wasi`) and
`-DFTL_ARCH_WASM32 -DFTL_OS_WASI` (`wasm32-wasi`).

## FTLC with CUDA

`ftlc-cuda-x64-linux` is the same `src/` compiled with `-DFTLC_CUDA=1`, which adds `src/cuda` and the lines between
`#if FTLC_CUDA` and `#endif`. It has generated sources of its own, and its runtime for the GPU is built first by its
stage 1. With `build/stage2` and `$flags` from above:

```sh
gen=build/gen/cuda; cuda="-DFTLC_CUDA=1 -include src/cuda/core_includes.h"; mkdir -p $gen build/rtmemo-cuda
build/stage2 -std=c++23 -O3 $cuda src/tools/mkembed.cpp -o build/mkembed-cuda && build/mkembed-cuda src $gen
build/stage2 -std=c++23 -O3 $cuda -Isrc -I$gen src/tools/mkimage.cpp -o build/mkimage-cuda
build/mkimage-cuda $gen/libimage.bin $gen/libimage_embed.cpp
build/stage2 $flags $cuda -Isrc -I$gen src/unity.cpp -static -o build/cuda-stage1
for at in 0x10000000 0x20000000; do
  build/cuda-stage1 -std=c++23 -O3 -Isrc/cuda/rt/include -I$gen --cuda-image=$at src/cuda/rt/image.cpp -o build/cuda-$at
done
build/mkembed-cuda --cuda build/cuda-0x10000000 build/cuda-0x20000000 $gen
build/cuda-stage1 $flags $cuda -DFTLC_CUDA_PREBUILT -Isrc -I$gen src/unity.cpp -static -o build/cuda-stage1c
top=$PWD; n=0
for f in src/tools/train/*.c src/tools/train/*.cpp src/cuda/train/*.cu; do for o in -O0 -O3; do n=$((n+1))
  mkdir -p build/rtmemo-cuda/$n
  (cd build/rtmemo-cuda && FTLC_RTMEMO_RECORD="$PWD/$n" FTLC_NOCACHE=1 "$top/build/cuda-stage1c" $o "$top/$f" -o /dev/null); done; done
build/mkembed-cuda --rtmemo build/rtmemo-cuda $gen
memo="-DFTLC_CUDA_PREBUILT -DFTLC_RTMEMO_IMAGE=$(sha256sum $gen/rtmemo.inc | cut -c1-64)"
build/cuda-stage1 $flags $cuda $memo -Isrc -I$gen src/unity.cpp -static -o build/cuda-stage2
build/cuda-stage2 $flags $cuda $memo -Isrc -I$gen src/unity.cpp -static -o build/cuda-stage3 && cmp build/cuda-stage2 build/cuda-stage3
```

`build/cuda-stage2` is `ftlc-cuda-x64-linux` of `checksums.txt`.
