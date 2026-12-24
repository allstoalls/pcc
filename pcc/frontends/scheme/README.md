# Scheme

`parse_source(text, filename)` reads a Scheme file into data nodes.
`programs.elaborate(text, filename)` turns it into a program of the functional
layer, which `pcc.ir.functional.compile_program` compiles to machine code. The
command line does not use this yet: `pcc FILE.ss` still reports that Scheme
cannot be compiled.

- `reader.py`: the R6RS lexical syntax and the Chez Scheme extensions: brackets,
  boxes, sized vectors, `#vfx`, `#vfl` and stencil vectors, gensyms, records,
  graph marks, `#%` primitives, `#;` and nested block comments, script headers
  and the reader modes `#!r6rs`, `#!chezscheme`, `#!fold-case` and
  `#!no-fold-case`. In `#!r6rs` mode the extensions are errors. Nesting is held
  on an explicit stack.
- `numbers.py`: exact and inexact reals, ratios, rectangular and polar complex
  numbers, radix and exactness prefixes, mantissa widths and `#` digits.

`tests/scheme/source_frontier.json` records which files of
`projects/ChezScheme-10.4.1` do not read. The one file listed is written for
another Scheme system and uses `#!void`, which Chez Scheme rejects too.
`tests/scheme/upstream_numbers.py` decides the checks of Chez Scheme's
`mats/5_3.ms` that need only number syntax.

A record datum `#[name ...]` is kept as written, since its fields depend on a
record type that exists at run time.

- `syntax.py`: scopes and `syntax-rules`. A name that a macro inserts is an
  alias with the scope of the macro, so neither side captures the other.
- `expansion.py`: the core forms, internal definitions and `letrec*`. A variable
  that is assigned, or read before its definition can have run, lives in a cell.
- `records.py`: `define-record-type` of R7RS and R6RS, with parents and protocols.
- `library.py`: the library, written in Scheme. Only the used part is compiled.
  Calls of `car`, `+`, `<` and similar names test for the usual types in place.
- `programs.py`: one file as one program.

A file is one R6RS program, so a continuation includes the forms after its
own. A program without `call/cc` runs in direct style, where `guard` leaves
frames at once. A program that names `call/cc` is compiled in
continuation-passing style: continuations can be entered any number of times,
and deep recursion uses memory, not the stack.

Of the 25 files in `projects/ChezScheme-10.4.1/examples`, 16 compile, and nine
of those use only names that the library has. This counts compilation, not
tested behavior. Not supported yet:

- `syntax-case` and other macros that run Scheme code during expansion, which
  most of Chez Scheme itself is written with, `library`, `import` and `module`,
  `eval`, and definitions after expressions in a body;
- integers beyond 63 bits, exact fractions and complex numbers, which stop the
  program with a message, and the text of a flonum;
- characters beyond U+00FF in strings, bytevectors and input ports;
- foreign functions, threads, timers and engines;
- memory for reference cycles, which needs the cycle scan of the managed runtime.
