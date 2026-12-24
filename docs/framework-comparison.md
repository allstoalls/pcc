# pcc and GraalVM: a recurring comparison

GraalVM is the closest project in purpose: one framework that takes in many
languages. The maintainer decided on 2026-12-24 to compare the two regularly.
The comparison shows where pcc stands. It sets no target and changes no
priority; [Python comes first](project-intent.md#python-comes-first).

Repeat it for each minor release of pcc and at least every three months. Read
the sources again, fill in the same rows and add a line to the log. State only
what a source or a pcc test shows, including the rows where pcc is behind.

## 2026-12-24

GraalVM: release 25.6.5.1 and documentation at
[7b92e53c](https://github.com/oracle/graal/tree/7b92e53c689d1a2b10f7a65b649365e980b50087).
pcc: this repository. This is a comparison of documents and source. No benchmark
was run, so it says nothing about speed.

| Question | GraalVM | pcc | Ahead |
| --- | --- | --- | --- |
| How does a language join? | As an [interpreter written in Java](https://github.com/oracle/graal/blob/7b92e53c689d1a2b10f7a65b649365e980b50087/truffle/README.md) on the Truffle framework. The Graal compiler turns hot parts into machine code while the program runs. | As a frontend that lowers source to PCC IR before the program runs. | Different aims |
| Cost of a language | The framework provides much of the implementation: object model, strings, interoperability and tools. | High. The Rust, Go and Java frontends have 12,000 to 18,000 lines each and are far from complete. | GraalVM |
| Languages that run real software | JavaScript, Python, Ruby and Java bytecode, WebAssembly, R, and C, C++ and others through LLVM bitcode. | Python and C. C++, Rust, Go and Java compile parts of their [target projects](multilanguage-status.md). | GraalVM |
| Input for C, C++ and Rust | [LLVM bitcode](https://github.com/oracle/graal/blob/7b92e53c689d1a2b10f7a65b649365e980b50087/docs/reference-manual/llvm/README.md) produced by another compiler. | Source, with pcc's own frontends. | pcc |
| Shared IR and optimization | One compiler graph and one optimizer serve every language. | All frontends share PCC IR and the backends. The verified [structured layer](design/pcc-ir-optimization.md) is opt-in, and no language uses it by default. | GraalVM |
| Calls between languages | One [message protocol](https://github.com/oracle/graal/blob/7b92e53c689d1a2b10f7a65b649365e980b50087/docs/reference-manual/polyglot-programming.md) between any two languages. | The C ABI and Python's C API. There is no common protocol. | GraalVM |
| Debugger and profiler | Shared by all languages through the instrumentation framework. | None shared. Python programs have no DWARF debug information. | GraalVM |
| Python compatibility | [GraalPy](https://github.com/oracle/graalpython) follows Python 3.13 and reports about 85% of CPython's tests as passing. C extensions are experimental and must be rebuilt. | Follows Python 3.15. CPython's `Lib/test` has no native pcc results yet. | GraalVM, by published evidence |
| Native program | Native Image compiles Java ahead of time under a [closed world](https://github.com/oracle/graal/blob/7b92e53c689d1a2b10f7a65b649365e980b50087/docs/reference-manual/native-image/NativeImageBasics.md). A Python program becomes an executable that contains the interpreter. | Python source becomes machine code. The executable contains no Python interpreter or libpython. | pcc |
| What it stands on | Java and a JDK. | Its own frontends, assembler, linker and runtime. CPython is the host of the first stage. | pcc |
| Builds itself | The compiler is a Java program and can be compiled by Native Image. | pcc compiles itself. The fixed point still needs [confirmation on all four targets](status.md). | Open |
| Memory | The collectors of the Java host. Native Image has a serial collector, and G1 on Linux outside the Community Edition. | One reference-counting collector with generational cycle collection. | Different aims |

What follows for pcc: the largest gaps are the cost of a new language, the
optional shared layer and the missing protocol between languages. The first two
are the subject of the [architecture inventory](design/pcc-ir-optimization.md).

## Log

| Date | GraalVM | Change since the previous comparison |
| --- | --- | --- |
| 2026-12-24 | 25.6.5.1 | First comparison. |
