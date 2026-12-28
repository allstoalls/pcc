# OCaml

`parse_source(text, filename)` reads an OCaml source file and returns a tree of
`Node`s. A name that ends in `.mli` is read as an interface, any other name as
an implementation. The grammar is that of OCaml 5.5.

`structures.elaborate(text, filename)` checks one implementation file and gives a
program of the shared functional layer (`pcc/ir/functional`), which compiles it to
machine code. Use `pcc FILE.ml -o OUT` for an implementation file.

- `lexer.py`: characters to tokens.
- `cursor.py`: the token cursor, names and paths, attributes and extension nodes.
- `core_types.py`, `patterns.py`, `expressions.py`, `classes.py`, `modules.py`:
  one part of the grammar each. The docstring of each class lists its node kinds.

## What is parsed

The whole grammar of compiled files: the core and module languages, classes and
objects, first-class modules, GADTs, labeled tuples, effect patterns, binding
operators, `(type a)` parameters, attributes and extension nodes.

- Operators are applications: `a + b` is `apply(var "+", a, b)` and `-x` is
  `apply(var "~-", x)`. A sign before a literal is part of the literal.
- Numbers keep their spelling. A string is `bytes`: the UTF-8 encoding of the
  source text with the escapes applied. A character is its code.
- Puns are written out: `{ x }`, `~x` and `~(x : t)` hold `x` as a variable.
- A node in brackets starts at its bracket.

Long lists, operator chains, `let ... in` chains and `else if` chains are read in
loops. Nested brackets, `fun` bodies and modules use Python's stack.

## What is not

- `ocaml.unsupported.module-parameter-extension`: an extension on the module
  parameter of a function type, `(module%ext M : S) -> t`.
- `ocaml.unsupported.nesting-depth`: nesting that exceeds Python's recursion
  limit, about 140 parentheses.
- Comments and documentation comments are skipped. They are not in the tree.
- `;;` separates items and leaves no node.
- Toplevel directives such as `#use` are errors, as in every compiled file.
- The input is text, so invalid UTF-8 in a file is not diagnosed here.
- Whether a number fits its type is not checked. `1z` is a literal here, as in
  OCaml's own parser; the type checker rejects it.

## From syntax to terms

- `types.py`: types, constructors, labels, scopes and type declarations.
- `evaluation.py`, `matches.py`: inference and lowering of expressions and
  patterns in one pass. Operands run from right to left, as OCaml's compilers do.
- `formats.py`: format strings, whose type depends on their text.
- `structures.py`: modules, signatures, functors and the whole program. Modules
  exist only here: each functor application elaborates the body again.
- `externals.py`: the primitives behind `external`.
- `library.py`: the usable part of the standard library, written in OCaml.

Unification and generalization are in `pcc/frontends/inference.py`, the
compilation of patterns in `pcc/ir/functional/matching.py`. Other languages can
use both.

An exception is an ordinary value that a function returns through a separate path.
`match ... with exception`, guards, local exceptions, lazy values, recursive data
and mutable fields work. Integers have 63 bits.

What is missing raises `ocaml.unsupported.*` with its position: objects and
classes, polymorphic variants, first-class and recursive modules, GADTs, optional
arguments, effects, boxed integers, and the text of a float. Also:

- A signature hides names and restricts types, but an abstract type still equals
  what it stands for. A program that breaks an abstraction is accepted.
- A value that may be mutable is never generalized. OCaml relaxes this where a
  type variable is only produced.
- A stack overflow ends the process. It does not raise `Stack_overflow`.
