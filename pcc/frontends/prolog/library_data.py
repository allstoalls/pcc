"""Builtin predicates about clauses, solutions and texts, written in Prolog."""

DATABASE = r"""
assertz(C) :- '$assert'(C, 1, assertz/1).
asserta(C) :- '$assert'(C, 0, asserta/1).

'$assert'(C, Last, Context) :-
    '$clause_parts'(C, H, B, Context), '$database'(H, D0),
    (  \+ integer(D0) -> D = D0
    ;  '$is_static'(H) -> '$no_access'(H, modify, static_procedure, Context)
    ;  '$new_database'(H, D)
    ),
    '$add_clause'(D, H, B, Last).

'$clause_parts'(C, H, B, Context) :-
    (  var(C) -> '$throw'(instantiation_error, Context)
    ;  C = user:D -> '$clause_parts'(D, H, B, Context)
    ;  C = (G :- B0) -> B = B0, ( nonvar(G), G = user:H0 -> H = H0 ; H = G ), '$check_clause'(H, B, Context)
    ;  H = C, B = true, '$check_clause'(H, B, Context)
    ).

'$check_clause'(H, B, Context) :-
    (  var(H) -> '$throw'(instantiation_error, Context)
    ;  \+ callable(H) -> '$throw'(type_error(callable, H), Context)
    ;  '$is_body'(B) -> true
    ;  '$throw'(type_error(callable, B), Context)
    ).

'$no_access'(H, Action, Kind, Context) :-
    '$name'(H, N), '$arity'(H, A), '$throw'(permission_error(Action, Kind, N/A), Context).

retract(C) :-
    '$clause_parts'(C, H, B, retract/1), '$database'(H, D),
    (  \+ integer(D) -> '$retract'(D, H, B)
    ;  '$is_static'(H), '$no_access'(H, modify, static_procedure, retract/1)
    ).

retractall(H) :- retract((H :- _)), fail.
retractall(_).

clause(H, B) :-
    (  var(H) -> '$throw'(instantiation_error, clause/2)
    ;  \+ callable(H) -> '$throw'(type_error(callable, H), clause/2)
    ;  nonvar(B), \+ callable(B) -> '$throw'(type_error(callable, B), clause/2)
    ;  '$database'(H, D),
       (  \+ integer(D) -> '$inspect'(D, H, B)
       ;  '$is_static'(H), '$no_access'(H, access, private_procedure, clause/2)
       )
    ).
"""

SOLUTIONS = r"""
bagof(T, G, L) :- '$solution_groups'(T, G, L, Vs, Gs), '$one_of'(Gs, Vs-S), L = S.
setof(T, G, L) :- '$solution_groups'(T, G, L, Vs, Gs), '$one_of'(Gs, Vs-S), '$sort'(S, 1, L).

% The solutions in groups that agree on the variables of the goal that are neither in the template nor
% bound by ^.
'$solution_groups'(T, G, L, Vs, Gs) :-
    '$can_be'(list, L, can_be/2), '$bound_variables'(G, T, Bound, Goal),
    '$variables'(Bound, Bs), '$variables'(Goal, Ws), '$without_variables'(Ws, Bs, Vs),
    findall(Vs-T, Goal, Ps), '$sort'(Ps, 2, Sorted), '$grouped'(Sorted, Gs).

'$bound_variables'(G, B0, B, Goal) :-
    ( nonvar(G), G = V^H -> '$bound_variables'(H, B0+V, B, Goal) ; B = B0, Goal = G ).

'$without_variables'([], _, []).
'$without_variables'([V|Vs], Bs, L) :-
    ( '$has_same'(Bs, V) -> L = M ; L = [V|M] ), '$without_variables'(Vs, Bs, M).
'$has_same'([X|Xs], Y) :- ( X == Y -> true ; '$has_same'(Xs, Y) ).

'$grouped'([], []).
'$grouped'([K-T|Ps], [K-[T|Ts]|Gs]) :- '$same_group'(Ps, K, Ts, Rest), '$grouped'(Rest, Gs).

'$same_group'([], _, [], []).
'$same_group'([L-T|Ps], K, Ts, Rest) :-
    (  '$is_variant'(L, K) -> L = K, Ts = [T|Us], Rest = R ; Ts = Us, Rest = [L-T|R] ), '$same_group'(Ps, K, Us, R).

'$is_variant'(A, B) :-
    (  A == B -> true
    ;  \+ ground(A), \+ ground(B),
       \+ \+ ( '$copy'(A, C), '$copy'(B, D), '$variables'(C, Vs), '$variables'(D, Ws),
                '$numbered'(Vs, 0), '$numbered'(Ws, 0), C == D )
    ).
'$numbered'([], _).
'$numbered'(['$variable'(N)|Vs], N) :- M is N + 1, '$numbered'(Vs, M).

subsumes_term(G, S) :- \+ \+ ( '$variables'(S, Vs), G = S, '$variables'(Vs, Ws), Vs == Ws ).

unify_with_occurs_check(A, B) :-
    (  var(A) -> ( var(B) -> A = B ; \+ '$occurs_in'(A, B), A = B )
    ;  var(B) -> \+ '$occurs_in'(B, A), A = B
    ;  compound(A) ->
       compound(B), '$name'(A, N), '$name'(B, N), '$arity'(A, M), '$arity'(B, M), '$unify_arguments'(1, M, A, B)
    ;  A = B
    ).

'$unify_arguments'(I, N, A, B) :-
    (  I > N -> true
    ;  '$argument'(I, A, X), '$argument'(I, B, Y), unify_with_occurs_check(X, Y),
       J is I + 1, '$unify_arguments'(J, N, A, B)
    ).

'$occurs_in'(V, T) :- '$variables'(T, Vs), '$has_same'(Vs, V).
"""

TEXTS = r"""
atom_length(A, N) :-
    '$must_be'(atom, A, atom_length/2), '$can_be'(integer, N, atom_length/2),
    (  integer(N), N < 0 -> '$throw'(domain_error(not_less_than_zero, N), atom_length/2) ; true ),
    '$atom_length'(A, N).

atom_chars(A, L) :-
    '$check_text'(A, L, atom_chars/2, chars), ( var(A) -> '$atom_of'(L, A) ; '$text_chars'(A, L) ).
atom_codes(A, L) :-
    '$check_text'(A, L, atom_codes/2, codes), ( var(A) -> '$atom_of'(L, A) ; '$text_codes'(A, L) ).

'$check_text'(A, L, C, Kind) :-
    '$list_end'(L, End),
    (  nonvar(End), End \== [] -> '$throw'(type_error(list, L), C)
    ;  nonvar(A) -> '$can_be'(atom, A, C), '$check_elements'(L, C, Kind, vars)
    ;  var(End) -> '$throw'(instantiation_error, C)
    ;  '$check_elements'(L, C, Kind, no_vars)
    ).

'$check_elements'(L, C, Kind, Vars) :-
    (  var(L) -> true
    ;  L = [X|Xs] ->
       (  var(X) -> ( Vars == vars -> true ; '$throw'(instantiation_error, C) )
       ;  '$check_element'(Kind, X, C)
       ),
       '$check_elements'(Xs, C, Kind, Vars)
    ;  true
    ).

'$check_element'(chars, X, C) :- ( '$is_character'(X) -> true ; '$throw'(type_error(character, X), C) ).
'$check_element'(codes, X, C) :-
    (  \+ integer(X) -> '$throw'(type_error(integer, X), C)
    ;  '$is_code'(X) -> true
    ;  '$throw'(representation_error(character_code), C)
    ).

'$is_code'(N) :- N >= 0, ( N < 0xd800 -> true ; N > 0xdfff, N =< 0x10ffff ).

put_char(C) :-
    ( var(C) -> '$throw'(instantiation_error, put_char/2) ; '$check_element'(chars, C, put_char/2), '$put'(C) ).

put_code(N) :-
    (  var(N) -> '$throw'(instantiation_error, put_code/2)
    ;  '$check_element'(codes, N, put_code/2), '$character_of'(N, C), '$put'(C)
    ).

char_code(C, N) :-
    (  var(C) ->
       (  var(N) -> '$throw'(instantiation_error, char_code/2)
       ;  '$check_element'(codes, N, char_code/2), '$character_of'(N, C)
       )
    ;  '$check_element'(chars, C, char_code/2), '$can_be'(integer, N, char_code/2), '$code_of'(C, N)
    ).

atom_concat(A, B, C) :-
    '$can_be'(atom, A, can_be/2), '$can_be'(atom, B, can_be/2), '$can_be'(atom, C, can_be/2),
    (  nonvar(A), nonvar(B) -> '$join'(A, B, C)
    ;  var(C) -> '$throw'(instantiation_error, atom_concat/3)
    ;  '$atom_length'(C, N),
       (  nonvar(A) ->
          '$atom_length'(A, I), I =< N, J is N - I, '$part'(C, 0, I, A), '$part'(C, I, J, B)
       ;  nonvar(B) ->
          '$atom_length'(B, J), J =< N, I is N - J, '$part'(C, I, J, B), '$part'(C, 0, I, A)
       ;  '$count'(0, N, I), J is N - I, '$part'(C, 0, I, A), '$part'(C, I, J, B)
       )
    ).

% The integers from the first to the second one.
'$count'(I, N, X) :- ( I =:= N -> X = I ; '$count_up'(I, N, X) ).
'$count_up'(I, _, I).
'$count_up'(I, N, X) :- J is I + 1, '$count'(J, N, X).

sub_atom(A, B, L, R, S) :-
    '$must_be'(atom, A, must_be/2), '$can_be'(atom, S, can_be/2),
    '$can_be_size'(B), '$can_be_size'(L), '$can_be_size'(R),
    '$atom_length'(A, N),
    (  nonvar(S) -> '$atom_length'(S, L), M is N - L, M >= 0, '$choose'(B, R, M), '$part'(A, B, L, S)
    ;  nonvar(B), nonvar(L) -> R0 is N - B - L, R0 >= 0, R = R0, '$part'(A, B, L, S)
    ;  nonvar(B), nonvar(R) -> L0 is N - B - R, L0 >= 0, L = L0, '$part'(A, B, L, S)
    ;  nonvar(B) -> M is N - B, M >= 0, '$choose'(L, R, M), '$part'(A, B, L, S)
    ;  nonvar(L) -> M is N - L, M >= 0, '$choose'(B, R, M), '$part'(A, B, L, S)
    ;  nonvar(R) -> M is N - R, M >= 0, '$choose'(B, L, M), '$part'(A, B, L, S)
    ;  '$count'(0, N, B), M is N - B, '$choose'(L, R, M), '$part'(A, B, L, S)
    ).

% Two numbers with this sum.
'$choose'(A, B, N) :-
    (  nonvar(A) -> B0 is N - A, B0 >= 0, B = B0
    ;  nonvar(B) -> A0 is N - B, A0 >= 0, A = A0
    ;  '$count'(0, N, A), B is N - A
    ).

'$can_be_size'(N) :-
    '$can_be'(integer, N, can_be/2),
    (  integer(N), N < 0 -> '$throw'(domain_error(not_less_than_zero, N), sub_atom/5) ; true ).

number_chars(N, L) :- '$number_text'(N, L, number_chars/2, chars).
number_codes(N, L) :- '$number_text'(N, L, number_codes/2, codes).

'$number_text'(N, L, C, Kind) :-
    (  ground(L) ->
       (  ( var(N) ; number(N) ) -> true ; '$throw'(type_error(number, N), C) ),
       '$list_end'(L, End), ( End == [] -> true ; '$throw'(type_error(list, L), C) ),
       '$check_elements'(L, C, Kind, no_vars), '$atom_of'(L, A), '$text_codes'(A, Codes),
       (  '$read_number'(Codes, M) -> N = M ; '$throw'(syntax_error(illegal_number), C) )
    ;  var(N) -> '$throw'(instantiation_error, C)
    ;  \+ number(N) -> '$throw'(type_error(number, N), C)
    ;  '$list_end'(L, End), nonvar(End), End \== [] -> '$throw'(type_error(list, L), C)
    ;  '$check_elements'(L, C, Kind, vars),
       ( integer(N) -> A = N ; '$float_codes'(N, Codes), '$atom_of'(Codes, A) ),
       ( Kind == chars -> '$text_chars'(A, L) ; '$text_codes'(A, L) )
    ).

% A number as the reader takes it: layout, a sign, and the digits up to the end.
'$read_number'([X|L], N) :-
    (  '$is_layout'(X) -> '$read_number'(L, N)
    ;  X =:= 0'- -> '$read_unsigned'(L, M), N is -M
    ;  '$read_unsigned'([X|L], N)
    ).

'$is_layout'(X) :- ( X =:= 32 -> true ; X >= 9, X =< 13 ).

'$read_unsigned'([0'0, K|L], N) :- '$radix'(K, R), !, L = [X|_], '$digit'(X, R, _), '$digits'(L, R, 0, N, []).
'$read_unsigned'([0'0, 0'\'|L], N) :- !, '$quoted_code'(L, N).
'$read_unsigned'([X|L], N) :-
    '$digit'(X, 10, _), '$digits'([X|L], 10, 0, I, R),
    ( R = [0'.|F] -> '$read_fraction'(F, [X|L], N) ; R == [], N = I ).

'$radix'(0'x, 16).
'$radix'(0'o, 8).
'$radix'(0'b, 2).

'$quoted_code'([0'\', 0'\'], 0'\').
'$quoted_code'([X], X) :- X =\= 0'\', X =\= 0'\\.

% An underscore can stand between two digits.
'$digits'(L, R, N0, N, Rest) :-
    (  L = [X|M], '$digit'(X, R, D) -> N1 is N0 * R + D, '$digits'(M, R, N1, N, Rest)
    ;  L = [0'_, X|M], '$digit'(X, R, _) -> '$digits'([X|M], R, N0, N, Rest)
    ;  N = N0, Rest = L
    ).

'$digit'(X, R, D) :-
    (  X >= 0'0, X =< 0'9 -> D is X - 0'0
    ;  X >= 0'a, X =< 0'f -> D is X - 0'a + 10
    ;  X >= 0'A, X =< 0'F, D is X - 0'A + 10
    ),
    D < R.
"""
