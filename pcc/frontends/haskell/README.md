# Haskell syntax

`parse_source(text, filename)` reads one `.hs` or `.hs-boot` file and returns
the `module` node of its tree. `resolve_fixities(module, imported)` then nests
the operators. There is no renaming, typing or code generation. The grammar is
that of GHC 9.14.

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
- Literate files (`.lhs`) and hsc2hs input (`.hsc`) are not read.

Checks that need names or types are left to later phases. So are the number of
arguments of clauses, duplicate definitions, a fixity declaration without its
definition, the exact forms that an arrow command may take, and extensions that
only permit a type or an instance.
