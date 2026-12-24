"""Why :mod:`_ast_parser` rejects a source, in the words of CPython.

The parser only stops at a token it cannot use. ``explain`` then reads the
statement again in the two passes of CPython's parser: the grammar below finds
the last token which that parser would have read, and the rules whose names
begin with ``invalid_`` then look for the known mistakes. The order of the
alternatives decides which mistake is reported, so it is CPython's.

An action in braces follows the items of an alternative. ``{a}`` gives the
item named ``a`` as its value and ``{=kind}`` a node of that kind. The others
raise an error, with the text after the colon as its message; ``_Reader.act``
lists them. An alternative with an action that gives None ends its rule.
"""
from _tokenize import looks_ahead
from token import (
    DEDENT, ENDMARKER, FSTRING_END, FSTRING_MIDDLE, FSTRING_START, INDENT, NAME,
    NEWLINE, NUMBER, OP, STRING, TSTRING_END, TSTRING_MIDDLE, TSTRING_START, TYPE_COMMENT,
)

# The recursion limit is for programs; this parser has its own.
__pcc_recursion_counts__ = ()
_DEEPEST = 5000

# A star after the name of a rule keeps its results for the second reading by
# CPython's parser, which decides whether an ``invalid_`` rule runs again.
_GRAMMAR = """\
file: statements? ENDMARKER
eval: expressions NEWLINE* ENDMARKER
func_type: '(' [type_expressions] ')' '->' expression NEWLINE* ENDMARKER
type_expressions: ','.expression+ ',' '*' expression ',' '**' expression
  | ','.expression+ ',' '*' expression | ','.expression+ ',' '**' expression
  | '*' expression ',' '**' expression | '*' expression | '**' expression | ','.expression+
func_type_comment: NEWLINE t=TYPE_COMMENT &(NEWLINE INDENT) {t} | invalid_double_type_comments
  | TYPE_COMMENT
interactive: compound_stmt NEWLINE | simple_stmts | NEWLINE
statements: statement+
statement: compound_stmt | simple_stmts
simple_stmts: simple_stmt !';' NEWLINE | ';'.simple_stmt+ [';'] NEWLINE
simple_stmt*: assignment | &"type" type_alias | &('import' | 'from' | "lazy") import_stmt
  | star_expressions | &'return' return_stmt | &'raise' raise_stmt | &'pass' pass_stmt
  | &'del' del_stmt | &'yield' yield_stmt | &'assert' assert_stmt | &'break' break_stmt
  | &'continue' continue_stmt | &'global' global_stmt | &'nonlocal' nonlocal_stmt
compound_stmt: &('def' | '@' | 'async') function_def | &'if' if_stmt | &('class' | '@')
  class_def
  | &('with' | 'async') with_stmt | &('for' | 'async') for_stmt | &'try' try_stmt
  | &'while' while_stmt | match_stmt
assignment: NAME ':' expression ['=' d=annotated_rhs {d}]
  | ('(' b=single_target ')' {b} | single_subscript_attribute_target) ':' expression ['='
  d=annotated_rhs {d}]
  | (z=star_targets '=' {z})+ annotated_rhs !'=' [TYPE_COMMENT] | single_target augassign ~ annotated_rhs
  | invalid_assignment
annotated_rhs: yield_expr | star_expressions
augassign: '+=' | '-=' | '*=' | '@=' | '/=' | '%=' | '&=' | '|=' | '^=' | '<<=' | '>>=' | '**='
  | '//='
return_stmt: 'return' [star_expressions]
raise_stmt: 'raise' expression 'from' expression | invalid_raise_stmt | 'raise' expression | 'raise'
pass_stmt: 'pass'
break_stmt: 'break'
continue_stmt: 'continue'
global_stmt: 'global' ','.NAME+
nonlocal_stmt: 'nonlocal' ','.NAME+
del_stmt: 'del' del_targets &(';' | NEWLINE) | invalid_del_stmt
yield_stmt: yield_expr
assert_stmt: invalid_assert_stmt | 'assert' expression [',' z=expression {z}]
import_stmt*: invalid_import | import_name | import_from
import_name: "lazy" 'import' dotted_as_names | 'import' dotted_as_names
import_from: invalid_import_from
  | lazy="lazy" 'from' a=('.' | '...')* b=dotted_name 'import' import_from_targets {lazy lazy a b}
  | "lazy" 'from' ('.' | '...')+ 'import' import_from_targets
  | 'from' ('.' | '...')* dotted_name 'import' import_from_targets
  | 'from' ('.' | '...')+ 'import' import_from_targets
import_from_targets: '(' a=import_from_as_names [','] ')' {a} | import_from_as_names !',' | '*'
  | invalid_import_from_targets
import_from_as_names: ','.import_from_as_name+
import_from_as_name: invalid_import_from_as_name | NAME ['as' z=NAME {z}]
dotted_as_names: ','.dotted_as_name+
dotted_as_name: invalid_dotted_as_name | dotted_name ['as' z=NAME {z}]
dotted_name: dotted_name '.' NAME {=name} | NAME
block*: NEWLINE INDENT a=statements DEDENT {a} | simple_stmts | invalid_block
decorators: a=('@' f=named_expression NEWLINE {f})+ {a}
class_def: decorators class_def_raw | class_def_raw
class_def_raw: invalid_class_def_raw
  | 'class' NAME [type_params] ['(' z=[arguments] ')' {z}] ':' block
function_def: decorators function_def_raw | function_def_raw
function_def_raw: invalid_def_raw
  | 'def' NAME [type_params] '(' [params] ')' ['->' z=expression {z}] ':' [func_type_comment] block
  | 'async' 'def' NAME [type_params] '(' [params] ')' ['->' z=expression {z}] ':' [func_type_comment] block
params: invalid_parameters | parameters
parameters: slash_no_default param_no_default* param_with_default* [star_etc]
  | slash_with_default param_with_default* [star_etc]
  | param_no_default+ param_with_default* [star_etc] | param_with_default+ [star_etc] | star_etc
slash_no_default: a=param_no_default+ '/' ',' {a} | a=param_no_default+ '/' &')' {a}
slash_with_default: param_no_default* param_with_default+ '/' ','
  | param_no_default* param_with_default+ '/' &')'
star_etc: invalid_star_etc | '*' param_no_default param_maybe_default* [kwds]
  | '*' param_no_default_star_annotation param_maybe_default* [kwds]
  | '*' ',' param_maybe_default+ [kwds] | kwds
kwds: invalid_kwds | '**' a=param_no_default {a}
param_no_default: a=param ',' TYPE_COMMENT? {a} | a=param TYPE_COMMENT? &')' {a}
param_no_default_star_annotation: a=param_star_annotation ',' TYPE_COMMENT? {a}
  | a=param_star_annotation TYPE_COMMENT? &')' {a}
param_with_default: param default ',' TYPE_COMMENT? | param default TYPE_COMMENT? &')'
param_maybe_default: param default? ',' TYPE_COMMENT? | param default? TYPE_COMMENT? &')'
param: NAME annotation?
param_star_annotation: NAME star_annotation
annotation: ':' a=expression {a}
star_annotation: ':' a=star_expression {a}
default: '=' a=expression {a} | invalid_default
if_stmt: invalid_if_stmt | 'if' named_expression ':' block elif_stmt
  | 'if' named_expression ':' block [else_block]
elif_stmt: invalid_elif_stmt | 'elif' named_expression ':' block elif_stmt
  | 'elif' named_expression ':' block [else_block]
else_block: invalid_else_stmt | 'else' &&':' b=block {b}
while_stmt: invalid_while_stmt | 'while' named_expression ':' block [else_block]
for_stmt: invalid_for_stmt | 'for' star_targets 'in' ~ star_expressions ':' [TYPE_COMMENT] block [else_block]
  | 'async' 'for' star_targets 'in' ~ star_expressions ':' [TYPE_COMMENT] block [else_block] | invalid_for_target
with_stmt: invalid_with_stmt_indent | 'with' '(' ','.with_item+ ','? ')' ':' [TYPE_COMMENT] block
  | 'with' ','.with_item+ ':' [TYPE_COMMENT] block | 'async' 'with' '(' ','.with_item+ ','? ')' ':' block
  | 'async' 'with' ','.with_item+ ':' [TYPE_COMMENT] block | invalid_with_stmt
with_item: expression 'as' star_target &(',' | ')' | ':') | invalid_with_item | expression
try_stmt: invalid_try_stmt | 'try' &&':' block finally_block
  | 'try' &&':' block except_block+ [else_block] [finally_block]
  | 'try' &&':' block except_star_block+ [else_block] [finally_block]
except_block: invalid_except_stmt_indent | 'except' expression ':' block
  | 'except' expression 'as' NAME ':' block | 'except' expressions ':' block | 'except' ':' block
  | invalid_except_stmt
except_star_block: invalid_except_star_stmt_indent | 'except' '*' expression ':' block
  | 'except' '*' expression 'as' NAME ':' block | 'except' '*' expressions ':' block
  | invalid_except_star_stmt
finally_block: invalid_finally_stmt | 'finally' &&':' a=block {a}
match_stmt: "match" subject_expr ':' NEWLINE INDENT case_block+ DEDENT | invalid_match_stmt
subject_expr: star_named_expression ',' star_named_expressions? {=tuple} | named_expression
case_block: invalid_case_block | "case" patterns guard? ':' block
guard: 'if' guard=named_expression {guard}
patterns: open_sequence_pattern | pattern
pattern: as_pattern | or_pattern
as_pattern: or_pattern 'as' pattern_capture_target | invalid_as_pattern
or_pattern: '|'.closed_pattern+
closed_pattern*: literal_pattern | capture_pattern | wildcard_pattern | value_pattern
  | group_pattern | sequence_pattern | mapping_pattern | class_pattern
literal_pattern: signed_number !('+' | '-') | complex_number | strings | 'None' | 'True' | 'False'
literal_expr: signed_number !('+' | '-') | complex_number
  | &(STRING | FSTRING_START | TSTRING_START) strings | 'None' {=None} | 'True' {=True}
  | 'False' {=False}
complex_number: signed_real_number '+' imaginary_number {=expression}
  | signed_real_number '-' imaginary_number {=expression}
signed_number: NUMBER | '+' NUMBER {=expression} | '-' NUMBER {=expression}
signed_real_number: real_number | '+' real_number {=expression} | '-' real_number {=expression}
real_number: real=NUMBER {real real}
imaginary_number: imag=NUMBER {imaginary imag}
capture_pattern: pattern_capture_target
pattern_capture_target: !"_" name=NAME !('.' | '(' | '=') {name}
wildcard_pattern: "_" !'='
value_pattern: attr !('.' | '(' | '=')
attr: name_or_attr '.' NAME {=attribute}
name_or_attr: attr | NAME
group_pattern: '(' pattern=pattern ')' {pattern}
sequence_pattern: '[' maybe_sequence_pattern? ']' | '(' open_sequence_pattern? ')'
open_sequence_pattern: maybe_star_pattern ',' maybe_sequence_pattern?
maybe_sequence_pattern: patterns=','.maybe_star_pattern+ ','? {patterns}
maybe_star_pattern: star_pattern | pattern
star_pattern*: '*' pattern_capture_target | '*' wildcard_pattern
mapping_pattern: '{' '}' | '{' double_star_pattern ','? '}'
  | '{' items_pattern ',' double_star_pattern ','? '}' | '{' items_pattern ','? '}'
  | invalid_mapping_pattern
items_pattern: ','.key_value_pattern+
key_value_pattern: (literal_expr | attr) ':' pattern
double_star_pattern: '**' target=pattern_capture_target {target}
class_pattern: name_or_attr '(' ')' | name_or_attr '(' positional_patterns ','? ')'
  | name_or_attr '(' keyword_patterns ','? ')'
  | name_or_attr '(' positional_patterns ',' keyword_patterns ','? ')' | invalid_class_pattern
positional_patterns: args=','.pattern+ {args}
keyword_patterns: ','.keyword_pattern+
keyword_pattern: NAME '=' pattern
type_alias: "type" NAME [type_params] '=' expression
type_params: invalid_type_params | '[' type_param_seq ']'
type_param_seq: a=','.type_param+ [','] {a}
type_param*: NAME [type_param_bound] [type_param_default] | invalid_type_param
  | '*' NAME [type_param_starred_default] | '**' NAME [type_param_default]
type_param_bound: ':' e=expression {e}
type_param_default: '=' expression
type_param_starred_default: '=' star_expression
expressions: expression (',' c=expression {c})+ [','] {=tuple} | expression ',' {=tuple}
  | expression
expression*: invalid_if_expression | invalid_expression | invalid_legacy_expression
  | if_expression | disjunction | lambdef
if_expression: disjunction 'if' disjunction 'else' expression {=conditional expression}
yield_expr: 'yield' 'from' expression {=yield expression}
  | 'yield' [star_expressions] {=yield expression}
star_expressions: star_expression (',' c=star_expression {c})+ [','] {=tuple}
  | star_expression ',' {=tuple} | star_expression
star_expression*: '*' bitwise_or {=starred} | expression
star_named_expressions: a=','.star_named_expression+ [','] {a}
star_named_expressions_sequence: a=','.star_named_expression_sequence+ [','] {a}
star_named_expression: '*' bitwise_or {=starred} | named_expression
star_named_expression_sequence: invalid_starred_expression_unpacking_sequence
  | star_named_expression
assignment_expression: NAME ':=' ~ expression {assigned :named expression}
named_expression: assignment_expression | invalid_named_expression | expression !':='
disjunction*: conjunction ('or' c=conjunction {c})+ {=expression} | conjunction
conjunction*: inversion ('and' c=inversion {c})+ {=expression} | inversion
inversion*: 'not' inversion {=expression} | comparison
comparison: bitwise_or compare_op_bitwise_or_pair+ {=comparison} | bitwise_or
compare_op_bitwise_or_pair: eq_bitwise_or | noteq_bitwise_or | lte_bitwise_or | invalid_noteq
  | lt_bitwise_or | gte_bitwise_or | gt_bitwise_or | notin_bitwise_or | in_bitwise_or
  | isnot_bitwise_or | is_bitwise_or
eq_bitwise_or: '==' bitwise_or
noteq_bitwise_or: (tok='!=' {unequal tok}) bitwise_or
lte_bitwise_or: '<=' bitwise_or
lt_bitwise_or: '<' bitwise_or
gte_bitwise_or: '>=' bitwise_or
gt_bitwise_or: '>' bitwise_or
notin_bitwise_or: 'not' 'in' bitwise_or
in_bitwise_or: 'in' bitwise_or
isnot_bitwise_or: 'is' 'not' bitwise_or
is_bitwise_or: 'is' bitwise_or
bitwise_or: bitwise_or '|' bitwise_xor {=expression} | bitwise_xor
bitwise_xor: bitwise_xor '^' bitwise_and {=expression} | bitwise_and
bitwise_and: bitwise_and '&' shift_expr {=expression} | shift_expr
shift_expr: shift_expr '<<' sum {=expression} | shift_expr '>>' sum {=expression}
  | invalid_arithmetic | sum
sum: sum '+' term {=expression} | sum '-' term {=expression} | term
term: term '*' factor {=expression} | term '/' factor {=expression}
  | term '//' factor {=expression} | term '%' factor {=expression} | term '@' factor {=expression}
  | invalid_factor | factor
factor*: '+' factor {=expression} | '-' factor {=expression} | '~' factor {=expression} | power
power: await_primary '**' factor {=expression} | await_primary
await_primary*: 'await' primary {=await expression} | primary
primary: primary '.' NAME {=attribute} | primary genexp {=function call}
  | primary '(' [arguments] ')' {=function call} | primary '[' slices ']' {=subscript} | atom
slices: a=slice !',' {a} | ','.(slice | starred_expression)+ [','] {=tuple}
slice: [expression] ':' [expression] [':' d=[expression] {d}] {=slice} | a=named_expression {a}
atom: NAME | 'True' {=True} | 'False' {=False} | 'None' {=None}
  | &(STRING | FSTRING_START | TSTRING_START) strings | NUMBER | &'(' (genexp | tuple | group)
  | &'[' (listcomp | list) | &'{' (dictcomp | setcomp | dict | set) | '...' {=ellipsis}
group: '(' a=(yield_expr | named_expression) ')' {a} | invalid_group
lambdef: 'lambda' [lambda_params] ':' expression {=lambda}
lambda_params: invalid_lambda_parameters | lambda_parameters
lambda_parameters: lambda_slash_no_default lambda_param_no_default* lambda_param_with_default*
  [lambda_star_etc]
  | lambda_slash_with_default lambda_param_with_default* [lambda_star_etc]
  | lambda_param_no_default+ lambda_param_with_default* [lambda_star_etc]
  | lambda_param_with_default+ [lambda_star_etc] | lambda_star_etc
lambda_slash_no_default: a=lambda_param_no_default+ '/' ',' {a}
  | a=lambda_param_no_default+ '/' &':' {a}
lambda_slash_with_default: lambda_param_no_default* lambda_param_with_default+ '/' ','
  | lambda_param_no_default* lambda_param_with_default+ '/' &':'
lambda_star_etc: invalid_lambda_star_etc
  | '*' lambda_param_no_default lambda_param_maybe_default* [lambda_kwds]
  | '*' ',' lambda_param_maybe_default+ [lambda_kwds] | lambda_kwds
lambda_kwds: invalid_lambda_kwds | '**' a=lambda_param_no_default {a}
lambda_param_no_default: a=lambda_param ',' {a} | a=lambda_param &':' {a}
lambda_param_with_default: lambda_param default ',' | lambda_param default &':'
lambda_param_maybe_default: lambda_param default? ',' | lambda_param default? &':'
lambda_param: NAME
string: s=STRING {string s}
field_text: t=FSTRING_MIDDLE {decoded t} | fstring_replacement_field
strings*: invalid_string_tstring_concat | a=(fstring | string)+ {strings a}
  | tstring+ {=t-string expression}
list: '[' [star_named_expressions_sequence] ']' {=list}
tuple: '(' [star_named_expression_sequence ',' [star_named_expressions_sequence]] ')' {=tuple}
set: '{' star_named_expressions_sequence '}' {=set display}
dict: '{' [double_starred_kvpairs] '}' {=dict literal} | '{' invalid_double_starred_kvpairs '}'
double_starred_kvpairs: a=','.double_starred_kvpair+ [','] {a}
double_starred_kvpair: '**' bitwise_or | kvpair
kvpair: expression ':' expression
for_if_clauses: for_if_clause+
for_if_clause: 'async' 'for' star_targets 'in' ~ disjunction ('if' z=disjunction {z})*
  | 'for' star_targets 'in' ~ disjunction ('if' z=disjunction {z})* | invalid_for_if_clause
  | invalid_for_target
listcomp: '[' star_named_expression for_if_clauses ']' {=list comprehension} | invalid_comprehension
setcomp: '{' star_named_expression for_if_clauses '}' {=set comprehension} | invalid_comprehension
genexp: '(' (assignment_expression | expression !':=' | starred_expression) for_if_clauses ')'
  {=generator expression}
  | invalid_comprehension
dictcomp: '{' kvpair for_if_clauses '}' {=dict comprehension}
  | '{' '**' expression for_if_clauses '}' {=dict comprehension}
arguments*: a=args [','] &')' {a} | invalid_arguments
args: ','.(starred_expression | (assignment_expression | expression !':=') !'=')+ [',' k=kwargs
  {k}] {=function call}
  | kwargs {=function call}
kwargs: ','.kwarg_or_starred+ ',' ','.kwarg_or_double_starred+ | ','.kwarg_or_starred+
  | ','.kwarg_or_double_starred+
starred_expression: invalid_starred_expression_unpacking | '*' expression {=starred}
  | invalid_starred_expression
kwarg_or_starred: invalid_kwarg | NAME '=' expression {=keyword} | a=starred_expression {a}
kwarg_or_double_starred: invalid_kwarg | NAME '=' expression {=keyword}
  | '**' expression {=unpacked keyword}
star_targets: a=star_target !',' {a} | star_target (',' c=star_target {c})* [','] {=tuple}
star_targets_list_seq: a=','.star_target+ [','] {a}
star_targets_tuple_seq: star_target (',' c=star_target {c})+ [','] | star_target ','
star_target*: '*' (!'*' star_target) {=starred} | target_with_star_atom
target_with_star_atom*: t_primary '.' NAME !t_lookahead {=attribute}
  | t_primary '[' slices ']' !t_lookahead {=subscript} | star_atom
star_atom: a=NAME {a} | '(' a=target_with_star_atom ')' {a}
  | '(' [star_targets_tuple_seq] ')' {=tuple} | '[' [star_targets_list_seq] ']' {=list}
single_target: single_subscript_attribute_target | a=NAME {a} | '(' a=single_target ')' {a}
single_subscript_attribute_target: t_primary '.' NAME !t_lookahead {=attribute}
  | t_primary '[' slices ']' !t_lookahead {=subscript}
t_primary: t_primary '.' NAME &t_lookahead {=attribute}
  | t_primary '[' slices ']' &t_lookahead {=subscript}
  | t_primary genexp &t_lookahead {=function call}
  | t_primary '(' [arguments] ')' &t_lookahead {=function call} | a=atom &t_lookahead {a}
t_lookahead: '(' | '[' | '.'
del_targets: a=','.del_target+ [','] {a}
del_target*: t_primary '.' NAME !t_lookahead {=attribute}
  | t_primary '[' slices ']' !t_lookahead {=subscript} | del_t_atom
del_t_atom: a=NAME {a} | '(' a=del_target ')' {a} | '(' [del_targets] ')' {=tuple}
  | '[' [del_targets] ']' {=list}
invalid_arguments: ((','.(starred_expression | (assignment_expression | expression !':=') !'=')+
  ',' kwargs) | kwargs) a=',' ','.(starred_expression !'=')+ {from a :iterable argument unpacking
  follows keyword argument unpacking}
  | a=expression b=for_if_clauses ',' [args | expression for_if_clauses] {span a b :Generator
  expression must be parenthesized}
  | a=NAME b='=' expression for_if_clauses {span a b :invalid syntax. Maybe you meant '==' or ':='
  instead of '='?}
  | (args ',')? a=NAME b='=' &(',' | ')') {span a b :expected argument value expression}
  | a=args b=for_if_clauses {unparenthesized a b}
  | args ',' a=expression b=for_if_clauses {span a b :Generator expression must be parenthesized}
  | a=args ',' args {order a}
invalid_kwarg: a=('True' | 'False' | 'None') b='=' {span a b :cannot assign to %s}
  | a=NAME b='=' expression for_if_clauses {span a b :invalid syntax. Maybe you meant '==' or ':='
  instead of '='?}
  | !(NAME '=') a=expression b='=' {span a b :expression cannot contain assignment, perhaps you
  meant "=="?}
  | a='**' expression '=' b=expression {span a b :cannot assign to keyword argument unpacking}
expression_without_invalid: disjunction 'if' disjunction 'else' expression {=conditional
  expression}
  | disjunction | lambdef
invalid_legacy_expression: a=NAME !'(' b=star_expressions {legacy a b}
invalid_type_param: '*' NAME colon=':' e=expression {bound colon e TypeVarTuple}
  | '**' NAME colon=':' e=expression {bound colon e ParamSpec}
invalid_expression: STRING a=(!STRING expression_without_invalid)+ STRING {span a a :invalid
  syntax. Is this intended to be part of the string?}
  | !(NAME STRING | SOFT_KEYWORD) a=disjunction b=expression_without_invalid {comma a b}
  | a=disjunction 'if' b=disjunction !('else' | ':') {span a b :expected 'else' after 'if'
  expression}
  | disjunction 'if' disjunction 'else' !expression {next :expected expression after 'else', but
  statement is given}
  | a=(pass_stmt | break_stmt | continue_stmt) 'if' disjunction 'else' simple_stmt {at a :expected
  expression before 'if', but statement is given}
  | a='lambda' [lambda_params] b=':' &FSTRING_MIDDLE {span a b :f-string: lambda expressions are
  not allowed without parentheses}
  | a='lambda' [lambda_params] b=':' &TSTRING_MIDDLE {span a b :t-string: lambda expressions are
  not allowed without parentheses}
invalid_if_expression: disjunction 'if' disjunction 'else' a='*' {at a :cannot unpack only part
  of a conditional expression}
  | disjunction 'if' disjunction 'else' a='**' {at a :cannot use dict unpacking on only part of a
  conditional expression}
invalid_named_expression*: a=expression ':=' expression {at a :cannot use assignment expressions
  with %s}
  | a=NAME '=' b=bitwise_or !('=' | ':=') {span a b :invalid syntax. Maybe you meant '==' or ':='
  instead of '='?}
  | !(list | tuple | genexp | 'True' | 'None' | 'False') a=bitwise_or '=' bitwise_or !('=' | ':=')
  {at a :cannot assign to %s here. Maybe you meant '==' instead of '='?}
invalid_assignment: a=invalid_ann_assign_target ':' expression {at a :only single target (not
  %s) can be annotated}
  | a=star_named_expression ',' star_named_expressions* ':' expression {at a :only single target
  (not tuple) can be annotated}
  | a=expression ':' expression {at a :illegal target for annotation}
  | (star_targets '=')* a=star_expressions '=' {target star a}
  | (star_targets '=')* a=yield_expr '=' {at a :assignment to yield expression not possible}
  | a=star_expressions augassign annotated_rhs {at a :'%s' is an illegal expression for augmented
  assignment}
invalid_ann_assign_target: list | tuple | '(' a=invalid_ann_assign_target ')' {a}
invalid_raise_stmt: a='raise' b='from' {span a b :did you forget an expression between 'raise'
  and 'from'?}
  | 'raise' expression a='from' {at a :did you forget an expression after 'from'?}
invalid_del_stmt: 'del' a=star_expressions {target del a}
invalid_assert_stmt: 'assert' a=expression '=' b=expression {span a b :cannot assign to %s here.
  Maybe you meant '==' instead of '='?}
  | 'assert' expression ',' a=expression '=' b=expression {span a b :cannot assign to %s here.
  Maybe you meant '==' instead of '='?}
  | 'assert' a=expression ':=' b=expression {span a b :cannot use named expression without
  parentheses here}
  | 'assert' expression ',' a=expression ':=' b=expression {span a b :cannot use named expression
  without parentheses here}
invalid_block: NEWLINE !INDENT {indent :expected an indented block}
invalid_comprehension: '[' a='**' b=expression for_if_clauses {span a b :cannot use dict
  unpacking in list comprehension}
  | '(' a='**' b=expression for_if_clauses {span a b :cannot use dict unpacking in generator
  expression}
  | ('[' | '{') a=star_named_expression ',' b=star_named_expressions for_if_clauses {span a b :did
  you forget parentheses around the comprehension target?}
  | ('[' | '{') a=star_named_expression b=',' for_if_clauses {span a b :did you forget parentheses
  around the comprehension target?}
invalid_parameters: a="/" ',' {at a :at least one parameter must precede /}
  | (slash_no_default | slash_with_default) param_maybe_default* a='/' {at a :/ may appear only
  once}
  | slash_no_default? param_no_default* invalid_parameters_helper a=param_no_default {at a
  :parameter without a default follows parameter with a default}
  | param_no_default* a='(' param_no_default+ ','? b=')' {span a b :Function parameters cannot be
  parenthesized}
  | (slash_no_default | slash_with_default)? param_maybe_default* '*' (',' | param_no_default)
  param_maybe_default* a='/' {at a :/ must be ahead of *}
  | param_maybe_default+ '/' a='*' {at a :expected comma between / and *}
invalid_default: a='=' &(')' | ',') {at a :expected default value expression}
invalid_star_etc: a='*' (')' | ',' (')' | '**')) {at a :named parameters must follow bare *}
  | '*' ',' TYPE_COMMENT {last :bare * has associated type comment}
  | '*' param a='=' {at a :var-positional parameter cannot have default value}
  | '*' (param_no_default | ',') param_maybe_default* a='*' (param_no_default | ',') {at a :* may
  appear only once}
invalid_kwds: '**' param a='=' {at a :var-keyword parameter cannot have default value}
  | '**' param ',' a=param {at a :parameters cannot follow var-keyword parameter}
  | '**' param ',' a=('*' | '**' | '/') {at a :parameters cannot follow var-keyword parameter}
invalid_parameters_helper: slash_with_default | param_with_default+
invalid_lambda_parameters: a="/" ',' {at a :at least one parameter must precede /}
  | (lambda_slash_no_default | lambda_slash_with_default) lambda_param_maybe_default* a='/' {at a
  :/ may appear only once}
  | lambda_slash_no_default? lambda_param_no_default* invalid_lambda_parameters_helper
  a=lambda_param_no_default {at a :parameter without a default follows parameter with a default}
  | lambda_param_no_default* a='(' ','.lambda_param+ ','? b=')' {span a b :Lambda expression
  parameters cannot be parenthesized}
  | (lambda_slash_no_default | lambda_slash_with_default)? lambda_param_maybe_default* '*' (',' |
  lambda_param_no_default) lambda_param_maybe_default* a='/' {at a :/ must be ahead of *}
  | lambda_param_maybe_default+ '/' a='*' {at a :expected comma between / and *}
invalid_lambda_parameters_helper: lambda_slash_with_default | lambda_param_with_default+
invalid_lambda_star_etc: '*' (':' | ',' (':' | '**')) {last :named parameters must follow bare
  *}
  | '*' lambda_param a='=' {at a :var-positional parameter cannot have default value}
  | '*' (lambda_param_no_default | ',') lambda_param_maybe_default* a='*' (lambda_param_no_default
  | ',') {at a :* may appear only once}
invalid_lambda_kwds: '**' lambda_param a='=' {at a :var-keyword parameter cannot have default
  value}
  | '**' lambda_param ',' a=lambda_param {at a :parameters cannot follow var-keyword parameter}
  | '**' lambda_param ',' a=('*' | '**' | '/') {at a :parameters cannot follow var-keyword
  parameter}
invalid_double_type_comments: TYPE_COMMENT NEWLINE TYPE_COMMENT NEWLINE INDENT {last :Cannot have
  two type comments on def}
invalid_with_item: expression 'as' a=expression &(',' | ')' | ':') {target star a}
invalid_for_if_clause: 'async'? 'for' (bitwise_or (',' bitwise_or)* [',']) !'in' {last :'in'
  expected after for-loop variables}
invalid_for_target: 'async'? 'for' a=star_expressions {target for a}
invalid_group: '(' a=starred_expression ')' {at a :cannot use starred expression here}
  | '(' a='**' expression ')' {at a :cannot use double starred expression here}
invalid_import: a='import' ','.dotted_name+ 'from' dotted_name {from a :Did you mean to use
  'from ... import ...' instead?}
  | 'import' token=NEWLINE {from token :Expected one or more names after 'import'}
invalid_dotted_as_name: dotted_name 'as' !(NAME (',' | ')' | ';' | NEWLINE)) a=expression {at a
  :cannot use %s as import target}
invalid_import_from_as_name: NAME 'as' !(NAME (',' | ')' | ';' | NEWLINE)) a=expression {at a
  :cannot use %s as import target}
invalid_import_from: 'from' ('.' | '...')* dotted_name a="lazy" 'import' import_from_targets {at
  a :use 'lazy from ... ' instead of 'from ... lazy import'}
invalid_import_from_targets: import_from_as_names ',' NEWLINE {last :trailing comma not allowed
  without surrounding parentheses}
  | token=NEWLINE {from token :Expected one or more names after 'import'}
invalid_with_stmt: ['async'] 'with' ','.(expression ['as' star_target])+ trailing=',' ':' {at
  trailing :the last 'with' item has a trailing comma}
  | ['async'] 'with' ','.(expression ['as' star_target])+ NEWLINE {last :expected ':'}
  | ['async'] 'with' '(' ','.(expressions ['as' star_target])+ ','? ')' NEWLINE {last :expected
  ':'}
invalid_with_stmt_indent: ['async'] 'with' ','.(expression ['as' star_target])+ ':' NEWLINE
  !INDENT {indent :expected an indented block after 'with' statement on line %d}
  | ['async'] 'with' '(' ','.(expressions ['as' star_target])+ ','? ')' ':' NEWLINE !INDENT
  {indent :expected an indented block after 'with' statement on line %d}
invalid_try_stmt: 'try' ':' NEWLINE !INDENT {indent :expected an indented block after 'try'
  statement on line %d}
  | 'try' ':' block !('except' | 'finally') {last :expected 'except' or 'finally' block}
  | 'try' ':' block* except_block+ a='except' b='*' expression ['as' NAME] ':' {span a b :cannot
  have both 'except' and 'except*' on the same 'try'}
  | 'try' ':' block* except_star_block+ a='except' [expression ['as' NAME]] ':' {at a :cannot have
  both 'except' and 'except*' on the same 'try'}
invalid_except_stmt: 'except' a=expression ',' expressions 'as' NAME ':' {from a :multiple
  exception types must be parenthesized when using 'as'}
  | 'except' expression ['as' NAME] NEWLINE {last :expected ':'}
  | 'except' NEWLINE {last :expected ':'}
  | 'except' expression 'as' a=expression ':' block {at a :cannot use except statement with %s}
invalid_except_star_stmt: 'except' '*' a=expression ',' expressions 'as' NAME ':' {from a
  :multiple exception types must be parenthesized when using 'as'}
  | 'except' '*' expression ['as' NAME] NEWLINE {last :expected ':'}
  | 'except' '*' (NEWLINE | ':') {last :expected one or more exception types}
  | 'except' '*' expression 'as' a=expression ':' block {at a :cannot use except* statement with
  %s}
invalid_finally_stmt: 'finally' ':' NEWLINE !INDENT {indent :expected an indented block after
  'finally' statement on line %d}
invalid_except_stmt_indent: 'except' expression ['as' NAME] ':' NEWLINE !INDENT {indent
  :expected an indented block after 'except' statement on line %d}
  | 'except' ':' NEWLINE !INDENT {indent :expected an indented block after 'except' statement on
  line %d}
invalid_except_star_stmt_indent: 'except' '*' expression ['as' NAME] ':' NEWLINE !INDENT {indent
  :expected an indented block after 'except*' statement on line %d}
invalid_match_stmt: "match" subject_expr NEWLINE {last :expected ':'}
  | "match" subject_expr ':' NEWLINE !INDENT {indent :expected an indented block after 'match'
  statement on line %d}
  | a="case" patterns guard? b=':' block {span a b :case statement must be inside match statement}
invalid_case_block: "case" patterns guard? NEWLINE {last :expected ':'}
  | "case" patterns guard? ':' NEWLINE !INDENT {indent :expected an indented block after 'case'
  statement on line %d}
invalid_as_pattern: or_pattern 'as' a="_" {at a :cannot use '_' as a target}
  | or_pattern 'as' a=expression {at a :cannot use %s as pattern target}
invalid_class_pattern: name_or_attr '(' a=invalid_class_argument_pattern {span a a :positional
  patterns follow keyword patterns}
invalid_mapping_pattern: '{' (items_pattern ',')? rest=double_star_pattern ',' items_pattern
  ','? '}' {at rest :double star pattern must be the last (right-most) subpattern in the mapping
  pattern}
invalid_class_argument_pattern: [positional_patterns ','] keyword_patterns ','
  a=positional_patterns {a}
invalid_if_stmt: 'if' named_expression NEWLINE {last :expected ':'}
  | 'if' named_expression ':' NEWLINE !INDENT {indent :expected an indented block after 'if'
  statement on line %d}
invalid_elif_stmt: 'elif' named_expression NEWLINE {last :expected ':'}
  | 'elif' named_expression ':' NEWLINE !INDENT {indent :expected an indented block after 'elif'
  statement on line %d}
invalid_else_stmt: 'else' ':' NEWLINE !INDENT {indent :expected an indented block after 'else'
  statement on line %d}
  | 'else' ':' block 'elif' {last :'elif' block follows an 'else' block}
invalid_while_stmt: 'while' named_expression NEWLINE {last :expected ':'}
  | 'while' named_expression ':' NEWLINE !INDENT {indent :expected an indented block after 'while'
  statement on line %d}
invalid_for_stmt: ['async'] 'for' star_targets 'in' star_expressions NEWLINE {last :expected
  ':'}
  | ['async'] 'for' star_targets 'in' star_expressions ':' NEWLINE !INDENT {indent :expected an
  indented block after 'for' statement on line %d}
invalid_def_raw: ['async'] 'def' NAME [type_params] '(' [params] ')' ['->' expression] ':'
  NEWLINE !INDENT {indent :expected an indented block after function definition on line %d}
  | ['async'] 'def' NAME [type_params] &&'(' [params] ')' ['->' expression] &&':' block
invalid_class_def_raw: 'class' NAME [type_params] ['(' [arguments] ')'] NEWLINE {last :expected
  ':'}
  | 'class' NAME [type_params] ['(' [arguments] ')'] ':' NEWLINE !INDENT {indent :expected an
  indented block after class definition on line %d}
invalid_double_starred_kvpairs: invalid_kvpair_unpacking [',']
  | ','.double_starred_kvpair+ ',' (invalid_kvpair | invalid_kvpair_unpacking)
  | expression a=':' &('}' | ',') {at a :expression expected after dictionary key and ':'}
invalid_kvpair_unpacking: a='**' b=if_expression {span a b :invalid double starred expression.
  Did you forget to wrap the conditional expression in parentheses?}
  | a='*' b=bitwise_or ':' expression {span a b :cannot use a starred expression in a dictionary
  key}
  | a='**' b=bitwise_or ':' expression {span a b :cannot use dict unpacking in a dictionary key}
  | expression ':' a='*' b=bitwise_or {span a b :cannot use a starred expression in a dictionary
  value}
  | expression ':' a='**' b=bitwise_or {span a b :cannot use dict unpacking in a dictionary value}
invalid_kvpair: a=expression !(':') {key a}
  | expression ':' a='*' bitwise_or {from a :cannot use a starred expression in a dictionary
  value}
  | expression ':' a='**' bitwise_or {from a :cannot use dict unpacking in a dictionary value}
  | expression a=':' &('}' | ',') {at a :expression expected after dictionary key and ':'}
invalid_starred_expression_unpacking: a='*' b=if_expression {span a b :invalid starred
  expression. Did you forget to wrap the conditional expression in parentheses?}
  | a='*' expression '=' b=expression {span a b :cannot assign to iterable argument unpacking}
invalid_starred_expression_unpacking_sequence: a='**' bitwise_or {at a :cannot use dict
  unpacking here}
  | invalid_starred_expression_unpacking
invalid_starred_expression: '*' {last :Invalid star expression}
invalid_string_tstring_concat: a=(fstring | string)+ b=tstring {mixed a b :cannot mix t-string
  literals with string or bytes literals}
  | a=tstring+ b=(fstring | string) {mixed a b :cannot mix t-string literals with string or bytes
  literals}
invalid_arithmetic: sum ('+' | '-' | '*' | '/' | '%' | '//' | '@') a='not' b=inversion {span a b
  :'not' after an operator must be parenthesized}
invalid_factor: ('+' | '-' | '~') a='not' b=factor {span a b :'not' after an operator must be
  parenthesized}
invalid_type_params: '[' token=']' {from token :Type parameter list cannot be empty}
invalid_noteq: a='<' b='>' {adjacent a b}
"""

# The rules of f-strings, which t-strings repeat with their own names.
_STRING_GRAMMAR = """\
fstring_middle: fstring_replacement_field | FSTRING_MIDDLE
fstring_replacement_field: '{' annotated_rhs '='? [fstring_conversion]
  [fstring_full_format_spec] '}'
  | invalid_fstring_replacement_field
fstring_conversion: a='!' b=NAME {conversion a b :f-string}
fstring_full_format_spec: ':' fstring_format_spec*
fstring_format_spec: t=FSTRING_MIDDLE {decoded t} | fstring_replacement_field
fstring: a=FSTRING_START b=fstring_middle* FSTRING_END {formatted a b}
invalid_fstring_replacement_field: '{' a='=' {at a :f-string: valid expression required before
  '='}
  | '{' a='!' {at a :f-string: valid expression required before '!'}
  | '{' a=':' {at a :f-string: valid expression required before ':'}
  | '{' a='}' {at a :f-string: valid expression required before '}'}
  | '{' !annotated_rhs {next :f-string: expecting a valid expression after '{'}
  | '{' annotated_rhs !('=' | '!' | ':' | '}') {next :f-string: expecting '=', or '!', or ':', or
  '}'}
  | '{' annotated_rhs '=' !('!' | ':' | '}') {next :f-string: expecting '!', or ':', or '}'}
  | '{' annotated_rhs '='? invalid_fstring_conversion_character
  | '{' annotated_rhs '='? ['!' NAME] !(':' | '}') {next :f-string: expecting ':' or '}'}
  | '{' annotated_rhs '='? ['!' NAME] ':' field_text* !'}' {next :f-string: expecting '}', or
  format specs}
  | '{' annotated_rhs '='? ['!' NAME] !'}' {next :f-string: expecting '}'}
invalid_fstring_conversion_character: '!' &(':' | '}') {next :f-string: missing conversion
  character}
  | '!' !NAME {next :f-string: invalid conversion character}
"""

_KINDS = {
    "NAME": NAME, "NUMBER": NUMBER, "STRING": STRING, "NEWLINE": NEWLINE, "INDENT": INDENT,
    "DEDENT": DEDENT, "ENDMARKER": ENDMARKER, "FSTRING_START": FSTRING_START,
    "FSTRING_MIDDLE": FSTRING_MIDDLE, "FSTRING_END": FSTRING_END, "TSTRING_START": TSTRING_START,
    "TSTRING_MIDDLE": TSTRING_MIDDLE, "TSTRING_END": TSTRING_END, "TYPE_COMMENT": TYPE_COMMENT,
}
_SOFT_KEYWORDS = ("_", "case", "lazy", "match", "type")
# These rules begin with themselves.
_RECURSIVE = (
    "attr", "bitwise_and", "bitwise_or", "bitwise_xor", "dotted_name", "primary", "shift_expr",
    "sum", "t_primary", "term",
)

# The operations of a grammar item.
_RULE, _TOKEN, _WORD, _KIND, _GROUP, _OPTIONAL, _REPEAT, _SEPARATED, _AHEAD, _NOT, _CUT, _FORCED = range(12)

_rules = {}


class _GrammarReader:
    """Turns the text of a rule into ``(items, action, invalid)`` alternatives.

    An item is ``(operation, argument, name, least)``, an action
    ``(verb, names, message)``.
    """

    def __init__(self, text):
        self.text = text
        self.position = 0

    def alternatives(self, closing):
        text = self.text
        result = []
        items = []
        action = None
        while True:
            while self.position < len(text) and text[self.position] == " ":
                self.position += 1
            c = text[self.position] if self.position < len(text) else ""
            if c == "|" or c == closing:
                result.append((items, action, len(items) == 1 and _is_invalid(items[0])))
                items = []
                action = None
                self.position += 1
                if c == closing:
                    return result
            elif c == "{":
                action = self.action()
            else:
                items.append(self.item())

    def action(self):
        text = self.text
        start = self.position + 1
        end = text.index("}", start)
        # A brace of the message is followed by its quote.
        while end + 1 < len(text) and text[end + 1] not in " )];":
            end = text.index("}", end + 1)
        self.position = end + 1
        head, _, message = text[start:end].partition(":")
        if head[0] == "=":
            return "=", [], head[1:]
        words = head.split()
        return words[0], words[1:], message

    def word(self):
        text = self.text
        start = self.position
        while self.position < len(text) and (text[self.position].isalpha() or text[self.position] == "_"):
            self.position += 1
        return text[start:self.position]

    def item(self):
        text = self.text
        name = ""
        if text[self.position].isalpha():
            start = self.position
            name = self.word()
            if text[self.position:self.position + 1] == "=":
                self.position += 1
            else:
                self.position = start
                name = ""
        if text.startswith("&&", self.position):
            self.position += 2
            return _FORCED, self.atom()[1], name, 0
        operation = -1
        if text[self.position] == "&":
            operation = _AHEAD
        elif text[self.position] == "!":
            operation = _NOT
        if operation >= 0:
            self.position += 1
            return operation, self.repeated(name), name, 0
        return self.repeated(name)

    def repeated(self, name):
        item = self.atom()
        c = self.text[self.position:self.position + 1]
        if c == ".":
            self.position += 1
            separated = self.atom()
            self.position += 1
            return _SEPARATED, (item, separated), name, 1
        if c == "?" or c == "*" or c == "+":
            self.position += 1
            if c == "?":
                return _OPTIONAL, item, name, 0
            return _REPEAT, item, name, 1 if c == "+" else 0
        return item[0], item[1], name, item[3]

    def atom(self):
        text = self.text
        c = text[self.position]
        if c == "(":
            self.position += 1
            return _GROUP, self.alternatives(")"), "", 0
        if c == "[":
            self.position += 1
            return _OPTIONAL, (_GROUP, self.alternatives("]"), "", 0), "", 0
        if c == "~":
            self.position += 1
            return _CUT, "", "", 0
        if c == "'" or c == '"':
            end = text.index(c, self.position + 1)
            word = text[self.position + 1:end]
            self.position = end + 1
            soft = c == '"' and (word.isalpha() or word == "_")
            return _WORD if soft else _TOKEN, word, "", 0
        name = self.word()
        if name.isupper():
            return _KIND, _KINDS.get(name, -1), "", 0
        return _RULE, name, "", 0


def _is_invalid(item):
    operation = item[0]
    if operation == _GROUP:
        return False
    if operation == _OPTIONAL or operation == _REPEAT:
        return _is_invalid(item[1])
    return operation == _RULE and item[1].startswith("invalid_") and item[1][8:] not in (
        "ann_assign_target", "class_argument_pattern")


def _read_rules(text):
    lines = []
    for line in text.split("\n"):
        if line.startswith(" "):
            lines[-1] += line[1:]
        elif line:
            lines.append(line)
    for line in lines:
        name, _, body = line.partition(": ")
        keeps = name[-1] == "*"
        if keeps:
            name = name[:-1]
        _rules[name] = (_GrammarReader(body + ";").alternatives(";"), keeps or name in _RECURSIVE)


class _Node:
    """A matched expression or token; ``start`` and ``end`` are positions."""

    def __init__(self, kind, start, end, parts, text):
        self.kind = kind
        self.start = start
        self.end = end
        self.parts = parts
        self.text = text


def _flat(value, result):
    if isinstance(value, list):
        for item in value:
            _flat(item, result)
    else:
        result.append(value)
    return result


def _invalid_target(node, use):
    """The first part of ``node`` that cannot be a target, or None."""
    kind = node.kind
    if kind == "list" or kind == "tuple":
        for part in _flat(node.parts, []):
            if part.kind != "token":
                found = _invalid_target(part, use)
                if found is not None:
                    return found
        return None
    if kind == "starred":
        return node if use == "del" else _invalid_target(_flat(node.parts, [])[1], use)
    if kind == "comparison" and use == "for":
        parts = _flat(node.parts, [])
        return _invalid_target(parts[0], use) if parts[1].text == "in" else None
    return None if kind == "name" or kind == "subscript" or kind == "attribute" else node


def _escape_error(body, is_bytes):
    """``(first, last, reason)`` of the first bad escape in a literal, or None.

    The places count the text as CPython's decoder gets it, where a character
    outside ASCII is written as ten.
    """
    place = 0
    position = 0
    length = len(body)
    while position < length:
        c = body[position]
        position += 1
        if c != "\\":
            place += 1 if c < "\x80" else 10
            continue
        first = place
        place += 1
        if position == length:
            return None
        letter = body[position]
        if letter >= "\x80":
            place += 5
            continue
        position += 1
        place += 1
        if letter == "x" or (not is_bytes and letter in "uU"):
            width = 2 if letter == "x" else 4 if letter == "u" else 8
            end = position
            while end < min(position + width, length) and body[end] in "0123456789abcdefABCDEF":
                end += 1
            place += end - position
            if end < position + width:
                return first, place, "truncated \\" + letter + "X" * width + " escape"
            if int(body[position:end], 16) > 0x10FFFF:
                return first, place, "illegal Unicode character"
            position = end
        elif letter == "N" and not is_bytes:
            reason = "malformed \\N character escape"
            if body[position:position + 1] != "{":
                return first, place, reason
            end = body.find("}", position)
            for c in body[position:end if end >= 0 else length]:
                place += 1 if c < "\x80" else 10
            if end < 0 or end == position + 1:
                return first, place, reason
            place += 1
            import unicodedata

            try:
                unicodedata.lookup(body[position + 1:end])
            except KeyError:
                return first, place, "unknown Unicode character name"
            position = end + 1
    return None


class _Reader:
    """Reads the tokens of ``parser`` by the grammar from a statement on."""

    def __init__(self, parser, first):
        self.parser = parser
        self.first = first
        self.mark = first
        self.fill = first               # the tokens CPython's parser has read
        self.invalid = False
        self.results = {}
        self.depth = 0                  # the rules that are being read
        self.place = None               # overrides where the tokenizer is

    # -- tokens and places -------------------------------------------------------

    def here(self):
        """The index of the next token, which is read if need be."""
        if self.mark == self.fill:
            parser = self.parser
            self.fill += 1              # a failure counts as a token
            if self.fill > len(parser.kinds):
                parser.fetch()
        return self.mark

    def token(self, index):
        parser = self.parser
        kind = parser.kinds[index]
        text = parser.texts[index]
        name = "token"
        if kind == NAME and text not in parser.keywords:
            name = "name"
        elif kind == NUMBER:
            name = "literal"
            if len(text) > 4000:
                self.check_number(index, text)
        return _Node(name, parser.starts[index], parser.ends[index], [], text)

    def check_number(self, index, text):
        try:
            self.parser.number(text)
        except ValueError as error:
            row = self.parser.starts[index][0]
            self.report(SyntaxError, str(error) + " - Consider hexadecimal for huge integer "
                        "literals to avoid decimal conversion limits.", row, 0, row, 0)

    def level(self):
        """How many brackets are open after the last matched token."""
        parser = self.parser
        level = 0
        for index in range(self.first, self.mark):
            if parser.kinds[index] == OP:
                if parser.texts[index] in "([{":
                    level += 1
                elif parser.texts[index] in ")]}":
                    level -= 1
        return level

    def current(self):
        """The row and column up to which CPython's tokenizer has read."""
        parser = self.parser
        if self.place is not None:
            return self.place
        if self.fill >= len(parser.kinds):
            return parser.tokens.place()
        row, column = parser.ends[self.fill - 1]
        if column < 0:                  # a DEDENT: it has read the spaces of the line
            following = [place for place in parser.starts[self.fill:] if place[1] >= 0]
            if following and following[0][0] == row:
                column = following[0][1]
            else:
                column = len(parser.lines[row - 1]) if row <= len(parser.lines) else 0
        return row, column

    # -- errors ------------------------------------------------------------------

    def report(self, kind, message, row, column, end_row, end_column):
        """Raise the error; columns count from 1 and are characters."""
        parser = self.parser
        reading = self.place is None and self.fill >= len(parser.kinds)
        text = parser.shown_line(row, 0 if reading else self.current()[0])
        offset = self.offset(text, row, column)
        end_offset = self.offset(text, end_row, end_column)
        raise kind(message, (parser.filename, row, offset, text, end_row, end_offset))

    def offset(self, text, row, column):
        """Columns are bytes of their own line for CPython, which counts the
        characters they make in the text it shows."""
        if column <= 0:
            return column
        lines = self.parser.lines
        line = lines[row - 1] if row <= len(lines) else ""
        if line.isascii() and text.isascii():
            return min(column, len(text) + 1)
        size = len(line[:column - 1].encode("utf-8")) + 1
        shown = text.encode("utf-8")
        if size > len(shown):
            return len(text) + 1
        return len(shown[:size].decode("utf-8", "replace"))

    def at_token(self, kind, message, index):
        parser = self.parser
        row, column = parser.starts[index]
        if column < 0:
            column = self.current()[1] - 1
        end_row, end_column = parser.ends[index]
        self.report(kind, message, row, column + 1, end_row, end_column + 1 if end_column >= 0 else -1)

    def at_last(self, kind, message):
        if self.fill > len(self.parser.kinds):
            row, column = self.current()
            self.report(kind, message, row, column, row, -1)
        self.at_token(kind, message, self.fill - 1)

    def between(self, message, start, end):
        self.report(SyntaxError, message, start[0], start[1] + 1, end[0], end[1] + 1)

    # -- matching ----------------------------------------------------------------

    def rule(self, name, alternatives):
        """The value of a rule at the next token, or None. Without a name it is
        a group of ``alternatives``. This one function does all of it, because
        an expression in brackets goes through twenty rules."""
        start = self.mark
        key = start
        results = None
        if name:
            start = self.here()
            alternatives, keeps = _rules[name]
            results = self.results.get(name)
            if results is None:
                results = {}
                self.results[name] = results
            # Keeping the other results as well only saves time: they are the
            # same as long as the invalid rules are on or off.
            key = start if keeps or self.invalid else -1 - start
            known = results.get(key)
            if known is not None:
                self.mark = known[1]
                return known[0]
        if self.depth == _DEEPEST:
            raise MemoryError("Parser stack overflowed - Python source too complex to parse")
        self.depth += 1
        invalid = self.invalid
        if name == "expression_without_invalid":
            self.invalid = False
        # A rule that begins with itself matches ever longer pieces.
        grows = name in _RECURSIVE
        longest = None
        mark = start
        while True:
            if grows:
                results[key] = (longest, mark)
                self.mark = start
            value = None
            for items, action, is_invalid in alternatives:
                if is_invalid and not self.invalid:
                    continue
                names = {}
                parts = []
                cut = False
                matched = True
                for item in items:
                    operation = item[0]
                    if operation == _RULE:
                        part = self.rule(item[1], None)
                    elif operation == _GROUP:
                        part = self.rule("", item[1])
                    elif operation == _CUT:
                        cut = True
                        continue
                    else:
                        part = self.match(item)
                    if part is None:
                        matched = False
                        break
                    if operation != _AHEAD and operation != _NOT:
                        parts.append(part)
                    if item[2]:
                        names[item[2]] = part
                if matched:
                    if action is not None:
                        value = self.act(action, names, parts, start)
                    else:
                        value = parts[0] if len(parts) == 1 else parts
                    break
                self.mark = start
                if cut:
                    break
            if not grows:
                break
            if value is None or self.mark <= mark:
                value = longest
                self.mark = mark
                break
            longest = value
            mark = self.mark
        self.invalid = invalid
        self.depth -= 1
        if name and not grows and name != "name_or_attr":
            results[key] = (value, self.mark)
        return value

    def match(self, item):
        """The value of a grammar item at the next token, or None."""
        operation, argument, _, least = item
        if operation == _RULE:
            return self.rule(argument, None)
        if operation == _GROUP:
            return self.rule("", argument)
        parser = self.parser
        if operation == _TOKEN:
            index = self.here()
            if parser.texts[index] != argument or parser.kinds[index] not in (OP, NAME):
                return None
        elif operation == _KIND:
            index = self.here()
            kind = parser.kinds[index]
            if argument < 0:            # SOFT_KEYWORD
                if kind != NAME or parser.texts[index] not in _SOFT_KEYWORDS:
                    return None
            elif kind != argument or (kind == NAME and parser.texts[index] in parser.keywords):
                return None
        elif operation == _WORD:
            index = self.here()
            if parser.kinds[index] != NAME or parser.texts[index] != argument:
                return None
        elif operation == _FORCED:
            index = self.here()
            if parser.kinds[index] != OP or parser.texts[index] != argument:
                self.known("expected '" + argument + "'", index)
        elif operation == _OPTIONAL:
            start = self.mark
            value = self.match(argument)
            if value is None:
                self.mark = start
                return []
            return value
        elif operation == _REPEAT:
            return self.repeat(argument, least)
        elif operation == _SEPARATED:
            return self.separated(argument[0], argument[1])
        else:
            start = self.mark
            value = self.match(argument)
            self.mark = start
            return [] if (value is not None) == (operation == _AHEAD) else None
        self.mark = index + 1
        return self.token(index)

    def known(self, message, index):
        self.between(message, self.parser.starts[index], self.parser.ends[index])

    def repeat(self, item, least):
        values = []
        while True:
            start = self.mark
            value = self.match(item)
            if value is None:
                self.mark = start
                return values if len(values) >= least else None
            values.append(value)

    def separated(self, separator, item):
        value = self.match(item)
        if value is None:
            return None
        values = [value]
        while True:
            start = self.mark
            if self.match(separator) is not None:
                value = self.match(item)
                if value is not None:
                    values.append(value)
                    continue
            self.mark = start
            return values

    # -- actions -----------------------------------------------------------------

    def act(self, action, names, parts, start):
        verb, arguments, message = action
        if verb == "=":
            return self.node(message, parts, start)
        if not arguments and not message:
            return names[verb]
        if verb == "assigned":
            if self.parser.version < 8:
                self.at_last(SyntaxError, "Assignment expressions are only supported in Python 3.8 and greater")
            return self.node(message, parts, start)
        if verb == "last":              # at the last token that was read
            self.at_last(SyntaxError, message)
        if verb == "next":              # at the next token
            self.at_token(SyntaxError, message, self.here())
        if verb == "indent":
            self.at_last(IndentationError,
                         message.replace("%d", str(self.parser.starts[start][0])))
        if verb == "target":
            return self.target(arguments[0], names[arguments[1]])
        values = _flat(names[arguments[0]], [])
        first = values[0]
        last = values[-1]
        if verb == "at":                # at a node
            self.between(message.replace("%s", self.name(first)), first.start, last.end)
        if verb == "from":              # from a node to where the tokenizer is
            row, column = self.current()
            self.report(SyntaxError, message, first.start[0], first.start[1] + 1, row, column)
        if verb == "span" or verb == "mixed":
            if verb == "mixed":
                first = last
            last = _flat(names[arguments[1]], [])[-1]
            self.between(message.replace("%s", self.name(first)), first.start, last.end)
        if verb == "string":
            return self.string(first, start)
        if verb == "strings":
            return self.strings(values, start)
        if verb == "formatted":
            return self.formatted(first, names[arguments[1]], start)
        if verb == "decoded":
            self.decoded(first)
            return first
        return self.check(verb, arguments, names, first, message)

    def target(self, use, node):
        found = _invalid_target(node, use)
        if found is not None:
            what = "cannot delete " if use == "del" else "cannot assign to "
            self.between(what + self.name(found), found.start, found.end)
        return None

    def check(self, verb, arguments, names, first, message):
        """The actions that look at their nodes before they raise."""
        second = names[arguments[1]] if len(arguments) > 1 and arguments[1] in names else None
        if verb == "comma":
            if first.text in ("print", "exec") or self.level() == 0:
                return None
            if first.end[0] > first.start[0]:
                self.between("invalid syntax. Perhaps you forgot a comma?",
                             (first.end[0], first.start[1]), first.end)
            self.between("invalid syntax. Perhaps you forgot a comma?", first.start, second.end)
        if verb == "legacy":
            if first.text not in ("print", "exec"):
                return None
            self.between("Missing parentheses in call to '" + first.text + "'. Did you mean "
                         + first.text + "(...)?", first.start, second.end)
        if verb == "bound":
            what = "constraints" if second.kind == "tuple" else "bound"
            row, column = self.current()
            self.report(SyntaxError, "cannot use " + what + " with " + arguments[2],
                        first.start[0], first.start[1] + 1, row, column)
        if verb == "adjacent":
            if first.end != second.start:
                return None
            self.between("invalid syntax.  Maybe you meant '!=' instead of '<>'?",
                         first.start, second.end)
        if verb == "unequal":
            if self.parser.flufl:
                if first.text != "<>":
                    self.at_last(SyntaxError, "with Barry as BDFL, use '<>' instead of '!='")
            return first
        if verb == "key":
            self.report(SyntaxError, "':' expected after dictionary key", first.start[0],
                        first.end[1], first.end[0], 0)
        if verb == "real" or verb == "imaginary":
            if (first.text[-1] in "jJ") != (verb == "imaginary"):
                self.between(verb + " number required in complex literal", first.start, first.end)
            return first
        if verb == "conversion":
            if first.end != second.start:
                self.between(message + ": conversion type must come right after the exclamation mark",
                             first.start, second.end)
            if second.text not in ("s", "r", "a"):
                self.between(message + ": invalid conversion character " + repr(second.text)
                             + ": expected 's', 'r', or 'a'", second.start, second.end)
            return second
        if verb == "lazy":
            module = _flat(names["b"], [])[0]
            if module.text == "__future__" and not names["a"]:
                self.between("lazy from __future__ import is not allowed", first.start, first.end)
            return first
        given = _flat(first.parts, [])
        if verb == "order":
            after = "positional argument follows keyword argument"
            for part in given:
                if part.kind == "unpacked keyword":
                    after += " unpacking"
                    break
            self.at_last(SyntaxError, after)
        # verb == "unparenthesized"
        given = [part for part in given if part.kind != "keyword" and part.kind != "unpacked keyword"
                 and part.text != ","]
        if len(given) > 1:
            self.between("Generator expression must be parenthesized", given[-1].start,
                         _flat(second, [])[-1].end)
        return None

    def name(self, node):
        """What CPython's messages call an expression."""
        return node.text if node.kind == "token" else node.kind

    def node(self, kind, parts, start):
        parser = self.parser
        last = self.mark - 1
        while last > start and parser.kinds[last] in (NEWLINE, INDENT, DEDENT):
            last -= 1
        return _Node(kind, parser.starts[start], parser.ends[last], parts, "")

    def string(self, token, start):
        text = token.text
        quote = 0
        while text[quote] not in "'\"":
            quote += 1
        prefix = text[:quote].lower()
        width = 3 if text[quote:quote + 3] in ("'''", '"""') and len(text) >= quote + 6 else 1
        body = text[quote + width:len(text) - width]
        is_bytes = "b" in prefix
        if is_bytes and not body.isascii():
            self.between("bytes can only contain ASCII literal characters", token.start, token.end)
        if "r" not in prefix:
            found = _escape_error(body, is_bytes)
            if found is not None:
                self.at_last(SyntaxError, _escape_message(found, is_bytes))
        node = self.node("literal", [], start)
        node.text = "b" if is_bytes else ""
        return node

    def strings(self, values, start):
        if len(values) == 1:
            return values[0]
        kinds = set()
        formatted = False
        for value in values:
            formatted = formatted or value.kind != "literal"
            kinds.add(value.kind == "literal" and value.text == "b")
        if len(kinds) > 1:
            self.at_last(SyntaxError, "cannot mix bytes and nonbytes literals")
        return self.node("f-string expression" if formatted else "literal", [], start)

    def formatted(self, opening, values, start):
        if "r" not in opening.text.lower():
            for value in values:
                if isinstance(value, _Node) and "\\" in value.text:
                    found = _escape_error(value.text, False)
                    if found is not None:
                        self.between(_escape_message(found, False), value.start, value.end)
        kind = "f-string expression" if "f" in opening.text.lower() else "t-string expression"
        return self.node(kind, [], start)

    def decoded(self, token):
        """CPython decodes a format specification without naming the place."""
        if "\\" in token.text and not self.parser.tokens.in_raw_string():
            found = _escape_error(token.text, False)
            if found is not None:
                raise UnicodeDecodeError("unicodeescape", token.text.encode("latin-1", "replace"),
                                         found[0], found[1], found[2])

    # -- the two readings --------------------------------------------------------

    def explain(self):
        """The error CPython raises for the source."""
        parser = self.parser
        error = self.attempt()
        if parser.allows_incomplete and self.reached_end():
            return self.made(_IncompleteInputError, "incomplete input")
        if error is None:
            last = self.fill - 1
            self.mark = self.first
            self.results = {}
            self.invalid = True
            error = self.attempt()
            self.invalid = False
        elif not isinstance(error, SyntaxError):
            return error
        if error is not None:
            return error if error is parser.failure or self.reached_end() else self.rest(error)
        kind = parser.kinds[last]
        if kind == INDENT or kind == DEDENT:
            return self.made(IndentationError,
                             "unexpected indent" if kind == INDENT else "unexpected unindent")
        try:
            self.known("invalid syntax", last)
        except SyntaxError as found:
            return self.rest(found)

    def attempt(self):
        self.depth = 0
        try:
            value = self.rule(self.parser.start_rule, None)
        except (SyntaxError, UnicodeError, ValueError) as error:
            return error
        if value is not None:
            # The two parsers disagree. Take the token this one stopped at.
            self.fill = max(self.fill, self.parser.index + 1)
        return None

    def reached_end(self):
        """Whether the last token that was read touches the end of the source."""
        parser = self.parser
        count = len(parser.kinds)
        if self.fill > count or (self.fill == count and parser.failure is None):
            return parser.tokens.ended
        last = self.fill - 1
        row, column = parser.ends[last]
        return row == len(parser.lines) and looks_ahead(
            parser.kinds[last], parser.texts[last], parser.lines[-1], column)

    def made(self, kind, message):
        try:
            self.at_last(kind, message)
        except SyntaxError as error:
            return error

    def rest(self, error):
        """A mistake that the tokenizer finds further on comes first."""
        parser = self.parser
        row = parser.starts[self.fill - 1][0]
        while parser.failure is None and parser.kinds[-1] != ENDMARKER:
            try:
                parser.fetch()
            except SyntaxError:
                pass
        failure = parser.failure
        if failure is None or parser.tokens.in_string():
            return error
        if not parser.failure_is_layout:
            return failure
        unclosed = parser.tokens.unclosed()
        if unclosed is not None and row > unclosed[1]:
            return parser.unclosed_error()
        return error


def _escape_message(found, is_bytes):
    first, end, reason = found
    if is_bytes:
        return "(value error) invalid \\x escape at position " + str(first)
    return ("(unicode error) 'unicodeescape' codec can't decode bytes in position "
            + str(first) + "-" + str(end - 1) + ": " + reason)


def several_statements(parser, place):
    """The error of a single statement that something else follows. The
    tokenizer was at ``place`` when the statement ended."""
    reader = _Reader(parser, 0)
    reader.place = place
    reader.fill = len(parser.kinds)
    return reader.made(
        SyntaxError, "multiple statements found while compiling a single statement")


def refusal(parser, message, count):
    """An error that CPython's parser raises itself, at the last of ``count`` tokens."""
    reader = _Reader(parser, 0)
    reader.fill = count
    return reader.rest(reader.made(SyntaxError, message))


def explain(parser):
    """The exception for the source that ``parser`` rejected.

    The statement before the one that failed is read again as well: a wrong
    ``else`` is a mistake of the statement it follows. CPython reads all of them
    again, which matters for ``match (a)``: it then misses the colon.
    """
    if not _rules:
        _read_rules(_GRAMMAR + _STRING_GRAMMAR
                    + _STRING_GRAMMAR.replace("fstring", "tstring").replace("FSTRING", "TSTRING")
                    .replace("f-string", "t-string").replace("tstring:", "tstring*:"))
    first = parser.reading_from
    if 0 <= parser.matching_from < first:
        first = parser.matching_from
    return _Reader(parser, first).explain()
