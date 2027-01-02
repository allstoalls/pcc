# MIT License, see LICENSE
# Copyright (c) 2026 Rysana, Inc.

# Builds ./ftlc-plugins: ftlc with the plugins listed in plugins/ftlc_plugins.inc (all eight when it is missing).
# Usage: sh plugins/build.sh, from any directory. FTLC names the ftlc to build with (default: ftlc on the PATH).
set -e
ftlc=$(command -v "${FTLC:-ftlc}") || { echo "plugins/build.sh: no ftlc: install it or set FTLC" >&2; exit 1; }
case $ftlc in /*) ;; *) ftlc=$PWD/$ftlc ;; esac
cd "$(dirname "$0")/.."
top=$PWD flags="-std=c++23 -O3" memo= static=-static
# The compiler runs on this machine and compiles for it. skip: the training programs (below) not for its target.
case $(uname -s)-$(uname -m) in
    Linux-x86_64) target=x64-linux skip= ;;
    Linux-aarch64) target=a64-linux skip=simd static= flags="$flags -DFTL_ARCH_A64 -DFTL_OS_LINUX -fsigned-char" ;;
    Darwin-arm64) target=a64-macos skip=simd static= flags="$flags -DFTL_ARCH_A64 -DFTL_OS_MACOS" ;;
    *) echo "plugins/build.sh: no ftlc for $(uname -s) $(uname -m): x86-64 Linux, arm64 Linux or macOS only" >&2
       exit 1 ;;
esac
sha256() { if command -v sha256sum > /dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -c1-64; }
[ -f plugins/ftlc_plugins.inc ] || printf '#include "%s"\n' data/json.cpp data/csv.cpp data/toml.cpp sql/sql.cpp \
    regex/re.cpp si/si.cpp soa/soa.cpp layout/layout.cpp > plugins/ftlc_plugins.inc

# The generated sources, as in docs/build.md.
mkdir -p build/gen
"$ftlc" $flags src/tools/mkembed.cpp -o build/mkembed && build/mkembed src build/gen $target
"$ftlc" $flags -Isrc -Ibuild/gen src/tools/mkimage.cpp -o build/mkimage
build/mkimage build/gen/libimage.bin build/gen/libimage_embed.cpp

build() { "$ftlc" $flags $memo -DFTLC_PLUGINS -Isrc -Iplugins -Ibuild/gen src/unity.cpp $static -o ftlc-plugins; }

# The precompiled runtime code that makes ftlc fast: a first build without it compiles src/tools/train and records
# the code, as in docs/build.md. Done again only when src/ changes.
digest=$(cut -d '"' -f 2 build/gen/ftlc_src_digest.h)
if ! grep -q "rtmemo_digest\[\] = \"$digest\"" build/gen/rtmemo.inc 2> /dev/null; then
    build
    rm -rf build/rtmemo && mkdir -p build/rtmemo && n=0
    for f in src/tools/train/*.c src/tools/train/*.cpp; do
        case ${f##*/} in "$skip".c | "$skip".cpp) continue ;; esac
        for o in -O0 -O3; do
            n=$((n + 1)) && mkdir -p "build/rtmemo/$n"
            (cd build/rtmemo && FTLC_RTMEMO_RECORD="$PWD/$n" FTLC_NOCACHE=1 "$top/ftlc-plugins" $o "$top/$f" \
                -o /dev/null) || { echo "plugins/build.sh: the training compile of $f $o failed" >&2; exit 1; }
        done
    done
    build/mkembed --rtmemo build/rtmemo build/gen
fi
memo=-DFTLC_RTMEMO_IMAGE=$(sha256 build/gen/rtmemo.inc)
build
./ftlc-plugins --plugins
