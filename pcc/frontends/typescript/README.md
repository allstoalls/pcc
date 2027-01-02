# TypeScript

`parse_source(text, filename)` reads one TypeScript 6 file and returns its syntax tree. Every construct is in
the tree or raises `SourceError` at its position. The classes `Node`, `Position` and `SourceError` are those of
`pcc/frontends/source_tree.py`.

`lowering.compile_source(text, filename, target, load=None)` compiles a program to machine code through the
functional layer (`pcc/ir/functional`). It removes the types and checks none of them, as `node` does: a program
with a type error compiles and runs. Use `pcc FILE.ts -o OUT` to load a local project.

| Module | Content |
| --- | --- |
| `lexer.py` | Tokens, read on request: the parser decides when a `/`, `}`, `>` or `<<` means something else |
| `cursor.py` | The current token, the grammar parameters (`await`, `yield`, `in`), semicolon insertion |
| `types.py` | Types, type parameters and arguments, members of object types |
| `patterns.py` | Binding patterns, parameters, member names, the order of modifiers |
| `expressions.py` | Expressions, arrow functions, assignment targets, object literals |
| `declarations.py` | Variables, functions, classes, interfaces, enums, namespaces, imports and exports |
| `statements.py` | Statements, the whole file and `parse_source` |
| `modules.py` | The files of a program, their order and their exports |
| `commonjs.py` | The function around a CommonJS file, which `require` calls |
| `module_paths.py` | Local project configuration, source paths and package entry points |
| `runtime_regexp.py` | The class `RegExp`, and the compiler of its patterns |
| `runtime_regexp_match.py` | Matching a compiled pattern against a text |
| `tree.py` | The program without types, with every name bound |
| `names.py`, `resolution.py`, `resolution_functions.py`, `resolution_statements.py` | From the syntax tree to `tree.py` |
| `blocks.py` | How values look in a running program, and blocks of terms |
| `for_await.py` | `for await` in terms of other statements |
| `variable_lowering.py`, `expression_lowering.py`, `call_lowering.py`, `statement_lowering.py`, `frame_lowering.py`, `class_lowering.py` | From `tree.py` to terms, one part of the language each |
| `lowering.py` | The whole program, the tables of its names and `compile_source` |
| `builtins.py` | The part of the standard library that programs can use |
| `runtime.py`, `runtime_*.py` | The routines behind it, in TypeScript with the operators of the layer |
| `runtime_lowering.py` | The meaning of those operators |

## Array and string storage

[Array operations](runtime_arrays.py) use counted field copies for overlapping
shifts, splice, bulk insertion and sparse concatenation. Join captures the
length before converting its separator. Each item is converted once in order.
[String operations](runtime_strings.py) count UTF-16 code units, so splitting
on an empty string can separate a surrogate pair. The
[functional layer](../../ir/functional/memory.py) passes borrowed spans to PCC
Python for growth, concatenation, join, repetition, search and literal replacement.
Callbacks, substitution patterns and symbol methods stay in the language layer.
The [program check](../../../tests/multilanguage/test_buffer_growth.py) compares
the output with Node and checks reference counts after two executions.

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

## What compiles

A program does what the same text does as a module in Node.js 22, and `console.log` prints the same characters.

- **Functions**: declarations, expressions, arrow functions, methods and closures, with default, rest and
  destructured parameters, any number of arguments and recursion. Ordinary functions get an unmapped
  `arguments` object containing the actual arguments. Arrow functions use the enclosing binding.
- **Variables**: `var`, `let` and `const` with their scopes. Each round of a `for` has its own `let`. Reading a
  variable before its initialization is a `ReferenceError`.
- **Statements**: `if`, `while`, `do`, `for`, `for`-`of`, `for`-`in`, `switch`, labels, `break`, `continue`,
  `return`, `throw`, and `try` with `catch` and `finally`.
- **Operators**: all of them, with the conversions of JavaScript, and `?.`, `??`, `in`, `instanceof`, `typeof`,
  `delete`, spread, destructuring and templates.
- **Objects**: literals, computed names, accessors, methods with `super`, and the order of enumeration. The functions
  of `Object` that read and change descriptors and prototypes work for objects, functions and classes.
- **Functions as constructors**: `new`, `instanceof`, `prototype` and `constructor` of ordinary functions, and
  classes that extend them. A constructor of a class without `extends` can return another object.
- **The text of a function** is its source between the first and the last token, and `function NAME() { [native code] }`
  for the standard library. The executable contains the sources of its functions only if something in the program can ask
  for such a text. A TypeScript function keeps its types there, where Node shows what its own conversion made.
- **`Function(...)` and `new Function(...)`** with texts that are constants in the source become ordinary functions of the
  program that see nothing but the global names. The list of parameters of a function inside such a text can be
  computed if the body does not use them. Every other text throws the `EvalError` of a host that does not allow strings as code.
- **`Proxy`** with all traps for objects and arrays, `Proxy.revocable`, and the functions of `Reflect`. The checks of what a
  trap returns are those of the specification. Programs without the name `Proxy` contain nothing of this.
- **Classes**: fields, methods, accessors, private names, static members and blocks, parameter properties,
  `extends`, `super`, and classes that extend `Error`.
- **Generators**: functions, methods and expressions with `yield` and `yield*`, and the methods `next`, `return` and
  `throw` of their objects. What follows a `yield` is a closure of the layer, so a generator costs no stack.
- **Promises**: `async` functions, methods and arrow functions, `await` in them, `new Promise`, `then`, `catch`,
  `finally`, `Promise.resolve`, `reject`, `all`, `allSettled`, `any`, `race` and `withResolvers`. The jobs run after the
  last statement in the order of the specification. A failed promise that nobody waits for ends the program like an
  error that nothing catches.
- **Iteration**: `for`-`of`, patterns, spread and `yield*` over arrays, strings, `Map`, `Set`, generators and objects with
  `Symbol.iterator`. A loop or pattern that ends early calls `return` of its source.
- **Enums**, constant ones too, whose values are constants or earlier members.
- **Imports** of local source files, with `export *`, default exports, namespaces, which are objects where a program
  uses them as values, and cycles. `import()` gives a promise of the namespace; the module runs with the program, and
  a module that nothing but `import()` reaches is refused unless it is one of Node's. The nearest `tsconfig.json` supplies `baseUrl`, `paths`, local `extends`, `allowJs` and
  module resolution settings. A `.js` import can resolve to a `.ts` file. Local `node_modules` packages can
  supply entry points through `main` and conditional `exports`. Declaration files never supply executable code.
- **CommonJS**: a `.js` or `.cjs` file without imports and exports runs when `require` first asks for it, with
  `exports`, `require`, `module`, `__filename`, `__dirname` and `this`. `require` of a text finds files, directories,
  packages and `.json` files as Node does, also in cycles. A module can import from such a file: the default import
  is `module.exports`, or what `esModuleInterop` makes of it in a project with `module` `commonjs`. JavaScript in
  `node_modules` needs no `allowJs`, and `tsconfig.json` does not change what it imports.
- **The modules of Node** are not part of this frontend. A project names their sources in `paths`, for example
  `"node:*": ["./library/*.ts"]`, which also serves `require("http")`. Such a module gives `require` the value of
  its export `"module.exports"`. If the project has a source for `node:globals`, that runs before all others, and what
  it assigns to members of `globalThis`, for example `globalThis.setTimeout = ...`, every file sees by name. A source
  for `node:globals/blob` supplies `Blob`, and is a part of the program only if something mentions that name.
- **Symbols**: `Symbol()`, `Symbol.for`, `keyFor` and `description`, symbols as keys everywhere, and the symbols
  `iterator`, `hasInstance`, `toPrimitive` and `toStringTag` and `asyncIterator` with their effect.
- **The standard library as values**: `Object`, `Promise`, `Math` and the others can be stored, passed, compared,
  called and constructed, and `constructor`, `prototype` and `Object.getPrototypeOf` lead to them. `Error` and `RegExp`
  work without `new`, also with `call`. A member that Node has and pcc lacks is refused when the program uses it, and
  so are a change of a member, a new member of a prototype, and a list of their names.
- **Typed arrays**: `ArrayBuffer`, `DataView` and the arrays of 8, 16, 32 and 64-bit integers and of both kinds of
  floating-point numbers, with their methods. Classes can extend them. Buffers that change their size are refused.
- **bigint**: integers of any size with their operators, comparisons, conversions and errors. Values of up to 62 bits
  are one word. The arithmetic of larger ones is in pcc's common runtime, `freestanding_integers.py`, which every
  language can use. A program that names no bigint carries none of it.
- **Async iteration**: async generators with their queue of requests, and `for await` over async and ordinary
  iterables.
- **Functions of C**: the module `pcc:system`, for libraries whose lower half is in pcc's common runtime. `call`
  takes the name and the kinds of the parameters and the result as texts, and the values. Typed arrays pass the
  address of their bytes, a text that of its units, and `textOf` makes a text of units. `inspect`
  and `format` give the texts of `console.log`. `runJobs` runs the jobs of promises, and `atEnd` gives a function that runs after the last
  statement, for example an event loop. `setContext` sets a value that goes along with async functions and the
  callbacks of promises, and `context` reads it. `runtime_system.py` describes the module.
- **Weak collections**: `WeakMap` and `WeakSet`. Each entry is kept in its key, so it ends with the key. Keys are
  objects, arrays, functions and classes; a symbol, `Map`, `Set` or promise as a key is refused (`weak-key`).
- **Dates**: the class `Date` in the time zone of the system. `Date.parse` reads the format of the specification and
  the other texts that V8 reads. The name of a time zone other than UTC and the forms of a locale are refused. The
  clock, the time zone and the seed of `Math.random` come from the C library.
- **The global object**: `globalThis` as a value, names that the program gives it, and `ReferenceError` for names that
  nobody has. A name that Node defines and nobody supplies is refused, so it never looks `undefined`.
- **Regular expressions** with the flags `d`, `g`, `i`, `m`, `s`, `u` and `y`: groups with and without names, back
  references, repetitions, assertions in both directions, and the older forms that only patterns without `u` have.
  `exec`, `test`, `match`, `matchAll`, `replace`, `replaceAll`, `search` and `split` use them. A pattern is compiled
  once, and a match needs no recursion.
- **Errors**: those of the language have the class and, with rare exceptions, the message of V8. An error that
  nothing catches prints `Uncaught` and its text to standard error, and the exit status is 1. The `stack` of an error
  is its text without lines for the calls, as in Node.js with `--stack-trace-limit=0`. `Error.prepareStackTrace` gets
  as many calls as `Error.stackTraceLimit` says, and nothing is known about them.

Of the standard library, `builtins.py` is the exact list: most methods of arrays and strings, `Map`, `Set`,
`Math` without `hypot`, `JSON`, `Number`, `Object`, the error classes, `Symbol.iterator`,
most of `Reflect`, `parseInt`, `parseFloat`, and `console.log` with its relatives.

`yield*` over an object of the program gives a new result object for each value, and not the object that `next` of
the other iterator returned.

Values: a number is an integer word if it is integral, at most 2^53 - 1 and not `-0`, and otherwise a double.
Digits are the shortest that read back as the number. A string holds UTF-16 code units. Objects are freed when
the last reference goes. Objects that refer to each other in a cycle are left to a collector.

## What does not compile

`SourceError` has the code `typescript.unsupported.` and one of these words, at the position of the construct:

| Code | Construct |
| --- | --- |
| `async` | `await` and `for await` outside a function |
| `regular-expression` | The flag `v`. When the program runs, also `\p{...}` |
| `tagged-template` | The literal |
| `decorator`, `accessor`, `using`, `namespace` | Decorators, `accessor` fields, `using`, namespaces with values |
| `arguments`, `meta-property` | `arguments` without an enclosing binding, `new.target`, `import.meta` |
| `import` | An import of a value that `load` does not find, `import()` of a module of the project that no import names, `export =` |
| `node-module` | `require` of a module of Node that the project has no source for |
| `import-assignment`, `namespace-object` | An assignment to an import, `import *` from `pcc:system` as a value |
| `global`, `builtin`, `builtin-method` | A name, a member or a method of the standard library that is not in `builtins.py` |
| `enum-value` | A member of an enum whose value needs a computation |
| `super`, `super-call` | Assignments to `super.x`; `super(...)` that is not a statement of its own in the constructor |
| `constructor-result`, `class-assignment`, `static-name` | A constructor of a class with `extends` that returns a value, an assignment to the name of a class, a static method `name` |
| `parameter-scope`, `switch-scope`, `function-scope`, `delete` | Rare forms whose scope or effect differs from the plain ones |
| `nesting-depth` | A program nested more deeply than the Python stack allows |

Some constructs show only when they run. They stop the program with status 1 and the same kind of message, and
no `catch` sees them:

- `number-format`: a fraction in another radix than 10.
- `time-zone`: the name of the local time zone in the text of a date, unless it is UTC.
- `function-text`, `function-constructor`: the text of a function whose list of parameters was computed, and `new` with the result of `bind`.
- `proxy-function`: a `Proxy` of a function or class.
- `letter-case`: the upper or lower case of a letter beyond ASCII, also for the flag `i`. `console-width`: a table of unusual characters.
- `console-object`, `console-format`, `json-reviver`, `iterator-return`,
  `sparse-array`, `prototype`, `computed-constructor`, `class-name`, `class-parent`, `builtin`,
  `builtin-method`, `builtin-property`, `builtin-receiver`: values and methods that the runtime does not know.

CommonJS files are strict code too, so `this` is `undefined` in a plain call. `require` of a name that the program
computes throws `MODULE_NOT_FOUND`, and so does a text for which there is no file. An import of a name that a CommonJS
file does not have is `undefined`, where a module that Node runs does not start.

What differs without a message: `**` and the functions of `Math` that JavaScript leaves to the implementation come
from the platform's mathematical library, whose last digit is not always that of V8. A recursion that is too deep ends the process instead of raising a `RangeError`, and a sort of 64 or more values may order them differently if the comparison contradicts itself.
