"""The builtin predicates that are written in Prolog: terms, output and operators.

Names with a dollar sign are not visible to a program. `library_data` and
`library_floats` have the rest of the builtins, `library_files` what a program
imports.
"""
from .library_data import DATABASE, SOLUTIONS, TEXTS
from .library_files import LIBRARY_FILES
from .library_floats import FLOATS

BUILTIN_MODULE = "builtins"

WRITER = r"""
% The options are w(Quoted, Numbervars, IgnoreOps).
write(T) :- '$start_term', '$write'(T, w(false, true, false), argument(1200)).
writeq(T) :- '$start_term', '$write'(T, w(true, true, false), argument(1200)).
print(T) :- '$start_term', '$write'(T, w(true, true, false), argument(1200)).
write_canonical(T) :- '$start_term', '$write'(T, w(true, false, true), argument(1200)).

% The context tells which operator has the term as its operand: right(Name, Priority, Type) for the
% operand after an infix or prefix operator, left(Priority, Type) for the one before. Or it is the
% highest priority that an argument can have without brackets.
'$write'(T, O, C) :-
    (  var(T) -> '$put_token'('_'), '$serial'(T, N), '$put'(N)
    ;  number(T) -> '$write_number'(T, C)
    ;  atom(T) -> '$write_atom'(T, O, C)
    ;  '$write_compound'(T, O, C)
    ).

'$write_number'(T, C) :-
    (  C = right(-, _, Type), '$is_prefix'(Type), T >= 0 ->
       '$put'(' ('), '$write_number'(T), '$put'(')')
    ;  '$write_number'(T)
    ).

'$write_number'(T) :- integer(T), !, '$put_token'(T).
'$write_number'(T) :- '$float_codes'(T, L), '$put_codes'(L).

'$write_atom'(A, w(Q, _, _), C) :-
    (  C \= argument(_), '$is_operator'(A) ->
       (  '$prefix_was_last' -> '$put'(' (')
       ;  C = right(_, _, _), '$needs_space' -> '$put'(' (')
       ;  '$put'('(')
       ),
       '$write_name'(Q, A), '$put'(')')
    ;  '$write_name'(Q, A)
    ).

'$write_name'(true, A) :- '$put_quoted'(A).
'$write_name'(false, A) :- '$put_token'(A).

'$write_compound'('$VAR'(N), w(_, true, _), _) :-
    integer(N), N >= 0, !,
    I is N mod 26 + 0'A, '$character_of'(I, L), '$put_token'(L),
    (  N < 26 -> true ; K is N // 26, '$put'(K) ).
'$write_compound'(T, O, _) :- O = w(_, _, true), !, '$write_functor'(T, O).
'$write_compound'([X|Xs], O, _) :- !,
    '$put'('['), '$write'(X, O, argument(999)), '$write_tail'(Xs, O).
'$write_compound'({T}, O, _) :- !, '$put'('{'), '$write'(T, O, argument(1200)), '$put'('}').
'$write_compound'(T, O, C) :-
    '$name'(T, N), '$arity'(T, A),
    (  '$operator'(A, N, P, Type) ->
       (  '$needs_brackets'(C, P, Type) ->
          '$put_bracket'(C), '$write_operator'(Type, N, P, T, O), '$put'(')')
       ;  '$write_operator'(Type, N, P, T, O)
       )
    ;  '$write_functor'(T, O)
    ).

'$write_tail'(Xs, O) :-
    (  var(Xs) -> '$put'('|'), '$write'(Xs, O, argument(999)), '$put'(']')
    ;  Xs = [X|Ys] -> '$put'(','), '$write'(X, O, argument(999)), '$write_tail'(Ys, O)
    ;  Xs == [] -> '$put'(']')
    ;  '$put'('|'), '$write'(Xs, O, argument(999)), '$put'(']')
    ).

'$write_functor'(T, O) :-
    '$name'(T, N), '$arity'(T, A), O = w(Q, _, _),
    '$write_name'(Q, N), '$put'('('), '$write_arguments'(1, A, T, O).

'$write_arguments'(I, N, T, O) :-
    '$argument'(I, T, X), '$write'(X, O, argument(999)),
    (  I =:= N -> '$put'(')') ; '$put'(','), J is I + 1, '$write_arguments'(J, N, T, O) ).

'$put_bracket'(C) :-
    (  '$prefix_was_last' -> '$put'(' (')
    ;  C = right(_, _, _), '$needs_space' -> '$put'(' (')
    ;  '$put'('(')
    ).

'$write_operator'(fy, N, P, T, O) :- '$write_prefix'(fy, N, P, T, O).
'$write_operator'(fx, N, P, T, O) :- '$write_prefix'(fx, N, P, T, O).
'$write_operator'(xf, N, P, T, O) :- '$write_postfix'(xf, N, P, T, O).
'$write_operator'(yf, N, P, T, O) :- '$write_postfix'(yf, N, P, T, O).
'$write_operator'(xfx, N, P, T, O) :- '$write_infix'(xfx, N, P, T, O).
'$write_operator'(xfy, N, P, T, O) :- '$write_infix'(xfy, N, P, T, O).
'$write_operator'(yfx, N, P, T, O) :- '$write_infix'(yfx, N, P, T, O).

'$write_prefix'(Type, N, P, T, O) :-
    O = w(Q, _, _), '$write_name'(Q, N), '$after_prefix',
    '$argument'(1, T, A), '$write'(A, O, right(N, P, Type)).

'$write_postfix'(Type, N, P, T, O) :-
    '$argument'(1, T, A), '$write'(A, O, left(P, Type)), O = w(Q, _, _), '$write_name'(Q, N).

'$write_infix'(Type, N, P, T, O) :-
    '$argument'(1, T, A), '$write'(A, O, left(P, Type)),
    (  N == (',') -> '$put'(',') ; N == '|' -> '$put'('|') ; O = w(Q, _, _), '$write_name'(Q, N) ),
    '$argument'(2, T, B), '$write'(B, O, right(N, P, Type)).

'$needs_brackets'(argument(M), P, _) :- P > M.
'$needs_brackets'(right(N, Q, Outer), P, Type) :-
    (  P > Q -> true
    ;  N == (-), '$is_prefix'(Outer), \+ '$is_prefix'(Type) -> true
    ;  P =:= Q, '$excludes_right'(Outer)
    ).
'$needs_brackets'(left(Q, Outer), P, Type) :-
    (  P > Q -> true ; P =:= Q, ( '$excludes_left'(Outer) -> true ; Type \== yf, Type \== Outer ) ).

'$excludes_right'(xfx).
'$excludes_right'(yfx).
'$excludes_right'(fx).
'$excludes_left'(xfx).
'$excludes_left'(xfy).
'$excludes_left'(xf).

'$is_prefix'(fy).
'$is_prefix'(fx).

'$is_operator'(A) :- '$operator'(2, A, _, _), !.
'$is_operator'(A) :- '$operator'(1, A, _, _), !.

% The operator with this number of operands. The table is a list of op(Fixity, Name, Priority, Type).
'$operator'(2, N, P, T) :- '$operators'(L), '$find_op'(L, infix, N, P, T).
'$operator'(1, N, P, T) :-
    '$operators'(L), ( '$find_op'(L, prefix, N, P0, T0) -> P = P0, T = T0 ; '$find_op'(L, postfix, N, P, T) ).

'$find_op'([op(F, N, P, T)|L], Fix, Name, Q, U) :-
    (  F == Fix, N == Name -> Q = P, U = T ; '$find_op'(L, Fix, Name, Q, U) ).

'$fixity'(fy, prefix).
'$fixity'(fx, prefix).
'$fixity'(xf, postfix).
'$fixity'(yf, postfix).
'$fixity'(xfx, infix).
'$fixity'(xfy, infix).
'$fixity'(yfx, infix).
"""

OPERATORS = r"""
op(P, T, N) :-
    (  ( var(P) ; var(T) ; var(N) ) -> '$throw'(instantiation_error, op/3)
    ;  N == '|' ->
       '$check_priority'(P), '$check_type'(T),
       (  '$fixity'(T, infix), ( P >= 1001 ; P =:= 0 ) -> '$add_op'(P, T, N)
       ;  '$throw'(permission_error(create, operator, '|'), op/3)
       )
    ;  atom(N), N \== [] ->
       '$check_op_name'(N), '$check_priority'(P), '$check_type'(T), '$add_op'(P, T, N)
    ;  '$check_op_names'(N, N), '$check_priority'(P), '$check_type'(T), '$add_ops'(N, P, T)
    ).

'$check_op_names'(L, _) :- var(L), !, '$throw'(instantiation_error, op/3).
'$check_op_names'([], _) :- !.
'$check_op_names'([N|L], All) :- !,
    (  var(N) -> '$throw'(instantiation_error, op/3)
    ;  atom(N) -> '$check_op_name'(N), '$check_op_names'(L, All)
    ;  '$throw'(type_error(atom, N), op/3)
    ).
'$check_op_names'(_, N) :- '$throw'(type_error(list, N), op/3).

'$check_op_name'(N) :-
    (  N == (',') -> '$throw'(permission_error(modify, operator, ','), op/3)
    ;  N == {} -> '$throw'(permission_error(create, operator, {}), op/3)
    ;  N == [] -> '$throw'(permission_error(create, operator, []), op/3)
    ;  true
    ).

'$check_priority'(P) :-
    (  \+ integer(P) -> '$throw'(type_error(integer, P), op/3)
    ;  ( P < 0 ; P > 1200 ) -> '$throw'(domain_error(operator_priority, P), op/3)
    ;  true
    ).

'$check_type'(T) :-
    (  \+ atom(T) -> '$throw'(type_error(atom, T), op/3)
    ;  '$fixity'(T, _) -> true
    ;  '$throw'(domain_error(operator_specifier, T), op/3)
    ).

'$add_ops'([], _, _).
'$add_ops'([N|L], P, T) :- '$add_op'(P, T, N), '$add_ops'(L, P, T).

% Priority 0 only takes the operator away.
'$add_op'(P, T, N) :-
    '$fixity'(T, F), '$operators'(L), '$without'(L, F, N, M),
    ( P =:= 0 -> C = M ; '$copy'([op(F, N, P, T)|M], C) ), '$set_operators'(C, _).

'$without'([], _, _, []).
'$without'([op(F, N, P, T)|L], Fix, Name, M) :-
    (  F == Fix, N == Name -> M = L ; M = [op(F, N, P, T)|M1], '$without'(L, Fix, Name, M1) ).

current_op(P, T, N) :-
    '$can_be_priority'(P), '$can_be_type'(T), '$can_be'(atom, N, can_be/2),
    findall(op(P, T, N), '$current_op'(P, T, N), L), '$one_of'(L, op(P, T, N)).

'$can_be_priority'(P) :- ( var(P) -> true ; '$check_priority'(P) ).
'$can_be_type'(T) :- ( var(T) -> true ; '$check_type'(T) ).

'$current_op'(P, T, N) :- '$operators'(L), '$one_of'(L, op(_, N, P, T)).
"""

TERMS = r"""
error(E, C) :- ( var(E) -> '$throw'(instantiation_error, error/2) ; throw(error(E, C)) ).

halt :- '$halt'(0).
halt(N) :-
    (  var(N) -> '$throw'(instantiation_error, halt/1)
    ;  \+ integer(N) -> '$throw'(type_error(integer, N), halt/1)
    ;  -2147483648 =< N, N =< 2147483647 -> '$halt'(N)
    ;  '$throw'(domain_error(exit_code, N), halt/1)
    ).

'$uncaught'(E) :-
    '$to_errors', '$put'('uncaught error: '), writeq(E), nl, '$halt'(2).

'$throw'(E, Context) :- throw(error(E, Context)).

'$one_of'([X|Xs], Y) :- '$one_of'(Xs, X, Y).
'$one_of'([], X, X).
'$one_of'([_|_], X, X).
'$one_of'([X|Xs], _, Y) :- '$one_of'(Xs, X, Y).

repeat.
repeat :- repeat.

compare(O, A, B) :-
    (  var(O) -> true
    ;  \+ atom(O) -> '$throw'(type_error(atom, O), compare/3)
    ;  ( O == (<) ; O == (=) ; O == (>) ) -> true
    ;  '$throw'(domain_error(order, O), compare/3)
    ),
    '$compare'(A, B, O).

functor(T, N, A) :-
    (  nonvar(T) -> '$name'(T, N), '$arity'(T, A)
    ;  ( var(N) ; var(A) ) -> '$throw'(instantiation_error, functor/3)
    ;  \+ integer(A) -> '$throw'(type_error(integer, A), functor/3)
    ;  A < 0 -> '$throw'(domain_error(not_less_than_zero, A), functor/3)
    ;  compound(N) -> '$throw'(type_error(atomic, N), functor/3)
    ;  A =:= 0 -> T = N
    ;  \+ atom(N) -> '$throw'(type_error(atom, N), functor/3)
    ;  A > 1023 -> '$throw'(representation_error(max_arity), functor/3)
    ;  '$compound'(N, A, T)
    ).

arg(N, T, A) :-
    (  var(N) -> '$throw'(instantiation_error, arg/3)
    ;  \+ integer(N) -> '$throw'(type_error(integer, N), arg/3)
    ;  N < 0 -> '$throw'(domain_error(not_less_than_zero, N), arg/3)
    ;  var(T) -> '$throw'(instantiation_error, arg/3)
    ;  \+ compound(T) -> '$throw'(type_error(compound, T), arg/3)
    ;  N >= 1, '$arity'(T, M), N =< M, '$argument'(N, T, A)
    ).

T =.. L :-
    (  var(T) -> '$term_of_list'(L, T)
    ;  '$can_be_list'(L, =.., 2), '$check_univ'(L), '$list_of_term'(T, L)
    ).

'$check_univ'(L) :-
    (  nonvar(L), L = [H|T], nonvar(H), '$list_end'(L, []) ->
       (  T \== [], \+ atom(H) -> '$throw'(type_error(atom, H), (=..)/2)
       ;  T == [], compound(H) -> '$throw'(type_error(atomic, H), (=..)/2)
       ;  true
       )
    ;  true
    ).

'$list_of_term'(T, L) :-
    (  compound(T) -> '$name'(T, N), '$arity'(T, A), L = [N|As], '$arguments_from'(1, A, T, As)
    ;  L = [T]
    ).

'$arguments_from'(I, N, T, As) :-
    (  I > N -> As = []
    ;  '$argument'(I, T, A), As = [A|Bs], J is I + 1, '$arguments_from'(J, N, T, Bs)
    ).

'$term_of_list'(L, T) :-
    '$list_end'(L, End),
    (  var(End) -> '$throw'(instantiation_error, (=..)/2)
    ;  End \== [] -> '$throw'(type_error(list, L), (=..)/2)
    ;  L == [] -> '$throw'(domain_error(non_empty_list, []), (=..)/2)
    ;  L = [H|As],
       (  var(H) -> '$throw'(instantiation_error, (=..)/2)
       ;  '$check_univ'(L), As == [] -> T = H
       ;  '$list_size'(As, N),
          (  N > 1023 -> '$throw'(representation_error(max_arity), (=..)/2) ; true ),
          '$compound'(H, N, T0), '$arguments_from'(1, N, T0, As), T = T0
       )
    ).

copy_term(T, C) :- '$copy'(T, C).

term_variables(T, L) :- '$can_be_list'(L, term_variables, 2), '$variables'(T, L).

sort(L, S) :- '$check_sort'(L, S, sort/2), '$sort'(L, 1, S).
keysort(L, S) :-
    '$check_sort'(L, S, keysort/2), '$check_pairs'(L), '$check_pair_list'(S), '$sort'(L, 2, S).

'$check_sort'(L, S, C) :-
    '$list_end'(L, End),
    (  var(End) -> '$throw'(instantiation_error, C)
    ;  End \== [] -> '$throw'(type_error(list, L), C)
    ;  '$list_end'(S, Last), ( var(Last) ; Last == [] ) -> true
    ;  '$throw'(type_error(list, S), C)
    ).

'$check_pairs'([]).
'$check_pairs'([X|L]) :-
    (  var(X) -> '$throw'(instantiation_error, keysort/2)
    ;  X = _-_ -> '$check_pairs'(L)
    ;  '$throw'(type_error(pair, X), keysort/2)
    ).

'$check_pair_list'(L) :-
    (  var(L) -> true
    ;  L = [X|M] ->
       (  ( var(X) ; X = _-_ ) -> '$check_pair_list'(M) ; '$throw'(type_error(pair, X), keysort/2) )
    ;  true
    ).

'$must_be'(T, X, C) :- ( var(X) -> '$throw'(instantiation_error, C) ; '$can_be'(T, X, C) ).
'$can_be'(T, X, C) :-
    (  var(X) -> true
    ;  T == atom, atom(X) -> true
    ;  T == integer, integer(X) -> true
    ;  T == list, '$list_end'(X, End), ( var(End) -> true ; End == [] ) -> true
    ;  '$throw'(type_error(T, X), C)
    ).
"""

EXPORTS = """
:- set_prolog_flag(double_quotes, codes).
:- module(builtins, [
    write/1, writeq/1, print/1, write_canonical/1, put_char/1, put_code/1, error/2,
    op/3, current_op/3, halt/0, halt/1, repeat/0, compare/3,
    functor/3, arg/3, (=..)/2, copy_term/2, term_variables/2,
    assertz/1, asserta/1, retract/1, retractall/1, clause/2, bagof/3, setof/3, subsumes_term/2,
    unify_with_occurs_check/2, sort/2, keysort/2, atom_length/2, atom_chars/2,
    atom_codes/2, char_code/2, atom_concat/3, sub_atom/5, number_chars/2, number_codes/2]).
"""

LIBRARIES = {
    BUILTIN_MODULE: "".join((EXPORTS, WRITER, OPERATORS, TERMS, DATABASE, SOLUTIONS, TEXTS, FLOATS)), **LIBRARY_FILES,
}
