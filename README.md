# pcc

[![PyPI](https://img.shields.io/pypi/v/python-cc)](https://pypi.org/project/python-cc/)
[![Python](https://img.shields.io/badge/python-3.15.3-blue)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**pcc compiles Python into native executables that run without CPython or
libpython.** The compiler is written in Python and has its own code generator,
linker and runtime.

pcc is experimental. It aims to [replace CPython](docs/compat/package-status.md#what-replacing-cpython-takes),
but [language coverage](docs/python-scorecard.md) and [package support](#packages)
are still incomplete.

## Install

For the latest compiler, start from a checkout. You need Git and
[uv](https://docs.astral.sh/uv/). uv reads [`.python-version`](.python-version)
and downloads CPython 3.15.3 if needed.

```sh
git clone https://github.com/allstoalls/pcc.git
cd pcc
uv sync --locked
```

[PyPI](https://pypi.org/project/python-cc/#files) offers `python-cc 0.1.7` as
source only. The [0.1.8 wheels](docs/status.md#release-candidate) for macOS
arm64, Linux x86_64, Linux arm64 and Windows x86_64 are still in testing.

## Quick start

Run these commands in the checkout on macOS or Linux. The first compilation
also builds the runtime and can take several minutes. Later builds reuse it.

```sh
cat > square.py <<'PY'
def square(n: int) -> int:
    return n * n

print(square(7))
PY

uv run pcc square.py -o square
./square
```

The executable prints `49`. To compile and run in one step, use
`uv run pcc square.py`.

`uv run pcc` runs the compiler on CPython (**pcc0**). To compile without a
host Python installation, use the [native compiler](docs/developer-reference.md#install-pcc1-from-source)
(**pcc1**). Once installed, it accepts the same arguments, for example
`pcc1 square.py -o square`.

## Performance

In a [comparison of eight programs](docs/performance/python-programs-2026-12-23.md),
pcc ran a typed loop faster and object-heavy code slower than CPython.

| Workload | Compiled by pcc0 | CPython 3.15.0 |
|---|---:|---:|
| 20 million steps of integer arithmetic | 0.84 s | 2.68 s |
| Build and drop linked lists of 5 million objects | 5.08 s | 1.48 s |

The table shows median wall time over five runs on an Apple M2 Max,
excluding compilation. For a closer look, the
[Python feature benchmarks](benchmarks/python/README.md) check results
against CPython and time compilation, whole programs and individual
operations separately for pcc0 and pcc1.

## Packages

The default installation includes no third-party wheels. These results
come from separate tests on **macOS arm64**.

| Package | What worked | What remains open |
|---|---|---|
| [NumPy 2.4.4](docs/compat/package-status.md#numpy-build-progress) | Both compilers built 19 extensions from a configured scalar build and passed nine upstream tests. | A fresh source build with pcc1, running after installation and the full test suite |
| [pproxy 1.9.5](docs/compat/package-status.md#other-packages) | An installed pcc1 ran HTTP and SOCKS5 before and after reload. | The 30-minute load test |
| [PyTorch 2.16.0](docs/reports/pytorch-claim-policy.md) | All 56 c10 tests built by pcc0 passed with substitutes for three dependencies. | Importing `torch` and running CPU tests |

`pcc1 -m pip install numpy` was tested with a [local distribution](docs/compat/package-status.md#from-source-to-an-installed-application)
that bundled a native wheel. Compiling the installed example timed out.
See [how pcc1 finds and installs packages](docs/developer-reference.md#install-application-packages-into-one-environment)
to try your own application.

## Documentation

- **Write a program**
  [Python examples](docs/examples.md) · [Compile C](docs/c-howto.md) ·
  [Other languages](docs/multilanguage-examples.md)
- **Use the compiler**
  [Command line](docs/developer-reference.md#command-modes) · [Call C from Python](docs/developer-reference.md#call-c-from-cpython) ·
  [Locale errors](docs/developer-reference.md#locale-troubleshooting)
- **Explore pcc features**
  [Virtual threads](docs/examples.md#virtual-threads) · [Value types](docs/examples.md#value-types) ·
  [Metal kernels](docs/examples.md#gpu-kernels) · [Proofs](docs/examples.md#proofs)
- **Work on pcc**
  [Architecture](docs/architecture/01-overview.md) · [Self-hosting](docs/developer-reference.md#bootstrap) ·
  [Status](docs/status.md) · [Contributing](AGENTS.md) · [Testing](docs/validation-workflow.md)

## License

[MIT](LICENSE)
