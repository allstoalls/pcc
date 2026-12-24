# Prolog syntax

`parse_source(text, filename, libraries=None)` reads a Prolog file and returns a
tree of `Node`s. It reads clauses, directives and terms. It resolves no names,
runs no goal and generates no code. The target is Scryer Prolog 0.10: its reader
decides what is accepted beyond ISO/IEC 13211-1.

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
