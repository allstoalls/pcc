# Scheme reader

`parse_source(text, filename)` reads a Scheme file into data nodes. Nothing is
expanded, analysed or compiled yet, and `pcc FILE.ss` still reports that
Scheme cannot be compiled.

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

Missing before a program can run: libraries and `syntax-case` expansion, the
core forms, lowering, and the run-time system (proper tail calls,
continuations, multiple values, numbers). A record datum `#[name ...]` is kept
as written, since its fields depend on a record type that exists at run time.
