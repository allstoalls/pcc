# TypeScript syntax

`parse_source(text, filename)` reads one TypeScript 6 file and returns its syntax tree. Nothing here
resolves names, checks types or generates code. Every construct is in the tree or raises `SourceError` at its
position. The classes `Node`, `Position` and `SourceError` are those of `pcc/frontends/source_tree.py`.

| Module | Content |
| --- | --- |
| `lexer.py` | Tokens, read on request: the parser decides when a `/`, `}`, `>` or `<<` means something else |
| `cursor.py` | The current token, the grammar parameters (`await`, `yield`, `in`), semicolon insertion |
| `types.py` | Types, type parameters and arguments, members of object types |
| `patterns.py` | Binding patterns, parameters, member names, the order of modifiers |
| `expressions.py` | Expressions, arrow functions, assignment targets, object literals |
| `declarations.py` | Variables, functions, classes, interfaces, enums, namespaces, imports and exports |
| `statements.py` | Statements, the whole file and `parse_source` |

## The tree

- A node stands at its first token. A `parenthesized` expression or type stays a node.
- The value of a node is its operator, keyword, name or literal. The children are in source order.
- An optional part has a kind of its own, such as `type_parameters`, `type_annotation`, `return_type`,
  `initializer`, `optional` (`?`), `definite` (`!`), `rest` (`...`) or `modifier`, so its absence is visible.
  A missing part of a three-part `for` is `omitted`, and a missing array element is `hole`.
- The value of `member`, `index` and `call` is `?.` where an optional chain has that link.
- A `number` is a float and a `bigint` an int. A `string` holds the UTF-16 code units of the literal: pairs of
  surrogates are joined, lone ones stay. A `template_text` holds the cooked and the raw text. A
  `regular_expression` holds the pattern and the flags.
- A destructuring assignment keeps its `array` and `object` literals. They are checked to be patterns.
- The value of `source_file` is `module` if an import, an export or `import.meta` occurs, and `script` otherwise.

## What is not parsed

- JSX: `typescript.unsupported.jsx`, at the first element. A `.tsx` file without elements parses.
- Source nested more deeply than the Python stack allows: `typescript.unsupported.nesting-depth`. Chains of
  members, calls, binary operators, conditions and `else if` do not nest.
- Comments are dropped, including `///` directives and JSDoc.

## What is not checked

These errors depend on scopes, on the enclosing function or on the compiler options, and belong to a later pass:

- duplicate and missing declarations, overloads without an implementation, undeclared private names and labels
- the places of `break`, `continue`, `super`, `new.target`, `infer` and `unique symbol`
- names that strict mode reserves (`let`, `static`, `yield`, ...), `with` in strict mode, `await` as a name in a
  static block, and `await` or `yield` in the parameters of a function that has them
- initializers and statements in ambient declarations, and the order of optional tuple elements
- the grammar inside a regular expression, beyond its end and its flags

`scripts/source_frontier.py typescript` parses the target sources and compares the result with
`tests/typescript/source_frontier.json`.
