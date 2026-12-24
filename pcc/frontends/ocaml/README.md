# OCaml syntax

`parse_source(text, filename)` reads an OCaml source file and returns a tree of
`Node`s. A name that ends in `.mli` is read as an interface, any other name as
an implementation. There is no typing, name resolution or code generation. The
grammar is that of OCaml 5.5.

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
