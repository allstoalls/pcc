# Haskell

`programs.elaborate(text, filename, sources, headers)` checks the types of a program and
returns it in the terms of the functional layer, `pcc/ir/functional`, which
`compile_program` turns into machine code. `sources` maps the names of further
modules to `(text, filename)`, with an `Options` when a build description says how
to read them, and `headers` those of included files to their texts. Use
`pcc Main.hs -o OUT` for a single program with the built-in libraries.

`packages.read_package(path, system, machine, flags)` reads the library of a
`.cabal` file. Its `sources()` go to `elaborate`, and its `c_code()` gives the C
files with the options that PCC's C compiler needs for them.

`parse_source(text, filename)` reads one `.hs`, `.lhs` or `.hs-boot` file and
returns the `module` node of its tree. `resolve_fixities(module, imported)` then
nests the operators. The grammar is that of GHC 9.14.

## From a program to terms

- `names.py`: modules, imports, exports and scopes.
- `types.py`: types and classes, and how written types are read. Inference itself
  is `pcc/frontends/inference.py`, which OCaml uses too.
- `evaluation.py`, `patterns.py`, `declarations.py`: checking, which produces the
  expressions of `core.py`. `deriving.py` writes derived instances as Haskell text,
  and `generics.py` those of `Generic` and `Generic1`.
- `pattern_synonyms.py`: a pattern synonym becomes one function that matches and
  one that builds. `families.py`: a type family becomes a class whose earlier
  parameters determine the last one, and an equation becomes an instance.
- `strict_syntax.py`: the bangs that the extension `Strict` implies.
- `solving.py`: a wanted constraint becomes a dictionary, a record of methods. A
  constraint under a quantifier becomes a function between dictionaries. It also
  decides `a ~ b` and `Coercible`, and makes the representation of a type for `Typeable`.
- `simplifier.py`: copies overloaded functions for the dictionaries that are known,
  and expands small functions. `strictness.py`: which arguments are always needed.
- `lowering.py`: to terms. What may never be needed is a `Delay`, and patterns go
  through the matching that the functional languages share. A newtype costs nothing.
- `library.py` and `library_*.py`: the standard library, in Haskell. The base is one
  module; `library_modules.py` says which names `Data.List` and others show, and
  `library_sources.py` has the modules that only their users compile.
- `library_prim.py`, `library_memory.py`: `GHC.Prim` on the bytes of the functional
  layer, and `Foreign` above it. Byte arrays never move, so each has an address.
- `library_handles.py`, `library_io.py`: files and their buffers. `library_io.py`
  shows a handle as the record `Handle__` of GHC, for libraries that work on it.
- `programs.py`: the modules of a program in order, and `elaborate`.

## What compiles

- Haskell 2010 and most of `GHC2021`: classes with superclasses, defaults, several
  parameters and functional dependencies, polymorphic recursion, records, `where`,
  guards, list comprehensions, `do`, literate files, and CPP.
- Extensions: GADTs, existential and higher-rank types, quantified constraints,
  scoped type variables, type applications, view patterns, bang patterns, multiway
  `if`, lambda case, record wildcards and puns, overloaded strings and lists,
  `Strict` and `StrictData`, and `deriving` with its four strategies.
- Open, closed and associated type families, equality constraints, constructors
  and numbers as types, and pattern synonyms, also bundled with a type.
- `GHC.Exts` and `GHC.Prim` with unboxed numbers, tuples, byte arrays, addresses
  and `State#`; `foreign import ccall` and `prim`; `Foreign` with pointers,
  `Storable` and `ForeignPtr`.
- `coerce`; `Typeable`, `Type.Reflection`, `Data` and `Generic`, also derived;
  default signatures.
- `Int`, `Word`, `Integer`, `Double`, `Float`, `Rational`, `Natural` and the integers of a
  fixed size; `Data.Fixed`; showing and reading them as GHC does; `Text.Printf`;
  exceptions; the arguments of the program; `IORef`, `ST` and arrays.
- Handles: buffering, seeking, binary mode, encodings and ends of lines, with one
  handle for strings, `Text` and `ByteString` in turn.
- The sources of `transformers`, `mtl`, `containers`, `pretty`, `bytestring`,
  `binary` and `text` that GHC 9.14 ships, without changes, and the C code of the
  last three with PCC's C compiler.

`tests/haskell/test_execution.py` compares programs with what `ghc` 9.6.7 prints.
Of GHC's 61 `nofib` programs under `imaginary` and `spectral`, 58 print the same as
with `ghc` on small inputs. `primetest` is too slow: it computes with numbers of a
hundred digits, and the library keeps an `Integer` of that size as a list. Of the
other two, one needs the package `random` and one has no `main`.

## What does not compile

`SourceError` has a code `haskell.unsupported.` with the construct: `data-family`,
`implicit-parameter`, `type-unboxed-sum`, `parallel-comprehension`,
`qualifier-transform`, `rebindable-syntax`, `expression-proc`,
`expression-splice`, `constraint-kinds`, `pattern-synonym-fields`, `module` for a
library that is missing, and others at their place. A quotation of Template
Haskell is refused with `template-haskell` only if the program can reach it, so
a library may contain some. Missing modules include threads and `STM`, and
`GHC.Prim` lacks `Array#`, `SmallArray#`, `pdep`, `pext` and `fma`.

PCC's C compiler has no vector types. A package whose C file for one machine uses
them, such as `text` with NEON, is built from its file for every machine. On
x86-64 the C files of `bytestring` and `text` include `x86intrin.h` or
`emmintrin.h` without such an alternative, so the two do not compile there yet.

What differs from GHC without a message:

- Kinds are not checked, and some wrong programs are accepted: an ambiguous type
  that only `Show` or `Eq` mentions, or two equal instances.
- The names and flags of a `Generic` representation are found at run time. A class
  cannot match `MetaData` or `MetaSel` in a type. `typeRepKind` fails when it runs.
- `reallyUnsafePtrEquality#` always answers that it does not know. An injective type
  family is an ordinary one. Characters beyond U+00FF belong to no class.
- The finalizers of a `ForeignPtr` run only at `finalizeForeignPtr`. A handle knows
  UTF-8, Latin-1 and bytes, does not ask whether it is a terminal, and
  `hGetBufNonBlocking` can wait.
- Lazy values that refer to themselves, such as `ones = 1 : ones`, are freed only by
  a collector of cycles. Functions, actions that repeat themselves and constructors
  that only their own functions mention have no cycle.
- A recursion that is too deep ends the process.

## Syntax

- `extensions.py`: languages, extension names and what they imply.
- `preprocessor.py`: the directives and macros of files with the CPP extension.
- `lexer.py`: characters to tokens, and the pragmas of the file header.
- `layout.py`: virtual braces and semicolons, with the parse-error rule.
- `type_parser.py`, `expression_parser.py`, `declaration_parser.py`,
  `module_parser.py`: one part of the grammar each, on `parser_base.py`.
- `fixity.py`: operator precedence.

## Arguments

- `language` and `extensions` are what a build description gives: a language name
  and switches such as `MagicHash` or `NoStarIsType`. The default is `GHC2021`.
  LANGUAGE pragmas of the file apply after them. An extension that changes
  scanning or parsing is off unless one of these turns it on.
- `definitions` maps macro names to their text: `"NAME"` or `"NAME(a,b)"`.
- `headers` maps the name in `#include` to the text of that file. An undefined
  name in `#if` is 0, but an included file that was not supplied stops the parse.

## The tree

- Operators stay a flat list, `operators` or `type-operators`, until
  `resolve_fixities` replaces them by `operation` and `type-operation` nodes.
  It uses the fixity declarations in scope and the table of imported operators.
  An operator that neither mentions is `infixl 9`.
- `f x y` is one `apply` node. Clauses of one function are one `function` node.
- Parentheses are `paren` nodes, except around a section, a context or a name.
- Pragmas with a meaning are nodes. An unknown pragma, and a line marker that a
  preprocessor left, becomes a node under `pragmas` of the module.
- Positions are those of the file itself. LINE pragmas do not change them. In a
  line with an expanded macro, the columns are those of the expanded text.

## What is not parsed

- `haskell.unsupported.cpp-include`: an included file that `headers` lacks.
- `haskell.unsupported.cpp-directive`, `haskell.unsupported.cpp-variadic-macro`:
  `#include_next`, `#import` and macros with `...`.
- `haskell.unsupported.module-signature`: `signature M where`.
- `haskell.unsupported.alternative-layout`: AlternativeLayoutRule.
- `haskell.unsupported.column-pragma`: `{-# COLUMN 3 #-}`.
- `haskell.unsupported.nesting-depth`: nesting that exceeds Python's recursion
  limit, about 100 nested blocks or 160 parentheses.
- Comments and documentation comments are skipped. They are not in the tree.
- hsc2hs input (`.hsc`) is not read.

Checks that need names or types are left to later phases. So are the number of
arguments of clauses, duplicate definitions, a fixity declaration without its
definition, the exact forms that an arrow command may take, and extensions that
only permit a type or an instance.
