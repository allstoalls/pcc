# Prolog

`lowering.compile_source(text, filename, target)` compiles one Prolog file to an
IR module with the entry `run`. Use `pcc FILE.pl -o OUT` to run its directives. [Execution](#execution) says what compiles.

`parse_source(text, filename, libraries=None)` reads a Prolog file and returns a
tree of `Node`s. It reads clauses, directives and terms, and resolves no names.
The target is Scryer Prolog 0.10: its reader decides what is accepted beyond
ISO/IEC 13211-1.

- `lexer.py`: characters to the tokens of one clause.
- `operators.py`: the operator table and the op/3 terms that change it.
- `terms.py`: the tokens of a clause to a term, with an explicit stack.
- `reader.py`: the file, and the directives that matter for reading.

## The tree

| Kind | Value | Children |
| --- | --- | --- |
| `program` | imported files with unknown operators, or `None` | the items of the file |
| `fact`, `directive`, `query` | | one term |
| `rule`, `grammar_rule` | | the two sides of `:-` or `-->` |
| `answer` | | an expected answer after a query; no clause |
| `end_of_file` | | none; the rest of the file is not read |
| `atom`, `var`, `integer`, `float` | the name or number | |
| `string`, `codes` | the text of a list of characters or of character codes | |
| `compound` | the name | the arguments |
| `list` | `None`, or `"\|"` if the last child is the tail | the elements |

`a + b`, `+(a, b)` and `'+'(a, b)` are the same tree. So are `[a|[b]]`, `[a, b]`
and `'.'(a, [b])`. `{a}` is the compound `{}` with one argument. A compound
starts at its name: `a + b` has the position of `+`. Long conjunctions nest to
the right, so walk them with a loop.

## Operators

`op/3` counts from the next clause on. A module declaration adds the operators
it exports, `use_module/1,2` those of the imported file, and `use_module(F, [])`
takes them back. The reader opens no file. The caller supplies `libraries`, a
mapping from the spelling in the directive (`"library(clpz)"`, `"../util"`) to
the source text or to `(priority, type, name)` entries. `module_operators` gives
the operators that a file exports.

Scryer does not define `|` as an operator. `library(dcgs)` exports it.

The flag `double_quotes` changes how later clauses read. It starts as `chars`.

## Not read, or read differently

- Term and goal expansion do not run. If an expansion produces op/3 directives,
  imports or flags, the clauses after it can read differently here.
- Only a directive itself changes the state. `:- (a -> op(...) ; true)` does not;
  Scryer rejects such a directive.
- There is no conditional compilation, as in Scryer: `:- if(...)` is a directive
  like any other.
- Scryer has no literal for rationals, and neither has this reader. `1 rdiv 3` is
  a compound.
- Back-quoted text is an error, as in Scryer.
- Scryer's reader also accepts some terms by accident, for example `[a -> b|c]`,
  `[x|y|z]` when `|` is a yfx operator, a postfix operator above 999 in an
  argument, and `([)` as the atom `[`. They are errors here, as the standard says.

## Execution

The whole path is pcc's: a file becomes terms of the
[functional layer](../../ir/functional), then IR and machine code. No C file, no
other Prolog system and no external tool take part.

What compiles:

- facts, rules and grammar rules; `,` `;` `->` `\+` `!` `call/1..9` `once/1`
  `catch/3` `throw/1` `findall/3` `bagof/3` `setof/3` with `^`
- `=` `\=` `==` `\==` `@<` `@=<` `@>` `@>=` `compare/3` `subsumes_term/2`
  `unify_with_occurs_check/2`, the type tests, `functor/3` `arg/3` `=..`
  `copy_term/2` `term_variables/2` `sort/2` `keysort/2`
- `is` and the arithmetic comparisons with integers, floats and `+ - * / // rem
  mod div min max >> << /\ \/ \ xor ^ gcd abs sign float truncate floor ceiling
  round float_integer_part float_fractional_part pi e epsilon`
- `atom_length/2` `atom_chars/2` `atom_codes/2` `atom_concat/3` `sub_atom/5`
  `char_code/2` `number_chars/2` `number_codes/2`
- `write/1` `writeq/1` `write_canonical/1` `nl/0` `put_char/1` `put_code/1`
  `op/3` `current_op/3` `halt/0,1`, and `print/1`, which Scryer does not have
- `assertz/1` `asserta/1` `retract/1` `retractall/1` `clause/2` and `dynamic/1`,
  with the logical update view: a call sees the clauses that existed when it began
- the libraries `lists`, `between`, `pairs`, `error`, `dcgs` and `iso_ext`, the
  last with `forall/2` `succ/2` `call_nth/2` `countall/2` only
- directives run in the order of the file, and `initialization/1` after it

A program that ends has status 0. A directive that fails is reported on the
standard error output, and the status is 1. An error that nothing catches stops
the program with status 2, and so does everything that is not supported but can
only be seen while the program runs.

### Limits

What does not compile is a `SourceError` with a code `prolog.unsupported.*` at its
position. Nothing is skipped. The codes:

| Code | What |
| --- | --- |
| `library`, `library-predicate`, `imported-file`, `included-file`, `module` | other libraries and files, and exports that a library here lacks |
| `unknown-imported-operators` | a clause that needs the operators of such a file |
| `internal-predicate` | names with `$`, which are internal to a Prolog system |
| `streams`, `read-term`, `write-term` | input, and output to a named stream |
| `big-integers`, `rationals`, `float-functions` | integers above 63 bits, `rdiv`, and `sqrt` `exp` `log` `sin` `**` and the like |
| `attributed-variables`, `tabling`, `goal-expansion`, `cyclic-terms` | |
| `prolog-flags`, `occurs-check-flag` | flags other than `double_quotes` |
| `name-starts-with-mark` | a name that starts with a combining mark |
| `dynamic-database` | `abolish/1` `current_predicate/1` |
| `late-dynamic`, `multifile`, `qualified-clause`, `consult`, `declaration-as-goal` | declarations and clauses that would need a second look at the file |
| `directive-before-definition` | a directive that uses clauses that follow it |
| `findall-with-tail` | `findall/4` |

Differences from Scryer that a program can notice:

- An integer result above 63 bits stops the program with a message. It never
  wraps, and `catch/3` does not see it.
- A file is one module. `Module:Goal` works for names that mean the same in the
  file; others stop the program.
- A goal whose name the program only builds from text at run time, and that no term
  of the program names, stops the program with a message.
- Unification makes cyclic terms, as in Scryer, but later work on such a term may
  not end.
- Grammar rules are translated even if the file does not import `dcgs`.

### How it works

A predicate is a function of its arguments and of a success continuation. Every
call is a tail call. Failure takes the newest choice point from a list on the
heap and calls its function. So neither recursion nor backtracking uses the native
stack, and `catch/3` is a choice point with a handler. A cut puts the list back to
what it was when the predicate began.

A clause that begins with tests makes no choice point until the first goal that
can bind an older variable. Clauses are selected by the first argument that is
not a variable in some clause, so `len([], 0)` and `len([_|T], N)` leave none. A
variable carries its age. A binding is put on the trail only if the variable is
older than the newest choice point, and a cut shortens the trail. A long
deterministic loop keeps nothing.

| Files | |
| --- | --- |
| `lowering.py`, `modules.py`, `grammar.py`, `goals.py` | the file, its names and directives |
| `selection.py`, `clauses.py`, `control.py`, `arithmetic.py`, `calls.py` | predicates, clauses, control constructs, expressions, goals that are terms |
| `code.py`, `machine.py`, `texts.py`, `builtins.py`, `database.py` | the routines that a program needs, as terms of the functional layer |
| `library.py`, `library_data.py`, `library_floats.py`, `library_files.py` | builtins and libraries written in Prolog |
| `unsupported.py` | builtins that are refused |
