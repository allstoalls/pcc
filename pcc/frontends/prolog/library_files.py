"""The libraries that a program can import, written in Prolog.

The names and the solutions are those of Scryer Prolog's libraries; the text
is not theirs.
"""

LISTS = r"""
:- module(lists, [member/2, select/3, append/2, append/3, foldl/4, foldl/5, memberchk/2, reverse/2, length/2,
    maplist/2, maplist/3, maplist/4, maplist/5, maplist/6, maplist/7, maplist/8, maplist/9, same_length/2,
    nth0/3, nth0/4, nth1/3, nth1/4, sum_list/2, transpose/2, list_to_set/2, list_max/2, list_min/2,
    permutation/2]).

member(X, [Y|Ys]) :- '$member'(Ys, Y, X).

% The last element leaves no choice point.
'$member'(_, X, X).
'$member'([Y|Ys], _, X) :- '$member'(Ys, Y, X).

memberchk(X, Xs) :- member(X, Xs), !.

append([], L, L).
append([X|Xs], L, [X|Ys]) :- append(Xs, L, Ys).

append([], []).
append([L|Ls], Xs) :- append(L, Rest, Xs), append(Ls, Rest).

select(X, [X|Xs], Xs).
select(X, [Y|Ys], [Y|Zs]) :- select(X, Ys, Zs).

reverse(Xs, Ys) :- '$reverse'(Xs, Ys, [], Ys).

% The third list gets as long as the result, so a partial first list ends the search too.
'$reverse'([], [], L, L).
'$reverse'([X|Xs], [_|Rs], L, Ys) :- '$reverse'(Xs, Rs, [X|L], Ys).

length(L, N) :-
    '$list_end'(L, End), '$list_size'(L, M),
    (  nonvar(N), \+ integer(N) -> '$throw'(type_error(integer, N), length/2)
    ;  integer(N), N < 0 -> '$throw'(domain_error(not_less_than_zero, N), length/2)
    ;  End == [] -> N = M
    ;  nonvar(End) -> fail
    ;  integer(N) -> K is N - M, K >= 0, '$make_list'(K, End)
    ;  N == End -> '$throw'(resource_error(finite_memory), length/2)
    ;  '$longer_lists'(End, N, M)
    ).

'$make_list'(0, []) :- !.
'$make_list'(N, [_|L]) :- M is N - 1, '$make_list'(M, L).

'$longer_lists'([], N, N).
'$longer_lists'([_|L], N, M) :- M1 is M + 1, '$longer_lists'(L, N, M1).

same_length([], []).
same_length([_|Xs], [_|Ys]) :- same_length(Xs, Ys).

maplist(G, L) :- '$maplist'(L, G).
'$maplist'([], _).
'$maplist'([A|As], G) :- call(G, A), '$maplist'(As, G).
maplist(G, L1, L2) :- '$maplist'(L1, L2, G).
'$maplist'([], [], _).
'$maplist'([A|As], [B|Bs], G) :- call(G, A, B), '$maplist'(As, Bs, G).
maplist(G, L1, L2, L3) :- '$maplist'(L1, L2, L3, G).
'$maplist'([], [], [], _).
'$maplist'([A|As], [B|Bs], [C|Cs], G) :- call(G, A, B, C), '$maplist'(As, Bs, Cs, G).
maplist(G, L1, L2, L3, L4) :- '$maplist'(L1, L2, L3, L4, G).
'$maplist'([], [], [], [], _).
'$maplist'([A|As], [B|Bs], [C|Cs], [D|Ds], G) :- call(G, A, B, C, D), '$maplist'(As, Bs, Cs, Ds, G).
maplist(G, L1, L2, L3, L4, L5) :- '$maplist'(L1, L2, L3, L4, L5, G).
'$maplist'([], [], [], [], [], _).
'$maplist'([A|As], [B|Bs], [C|Cs], [D|Ds], [E|Es], G) :-
    call(G, A, B, C, D, E), '$maplist'(As, Bs, Cs, Ds, Es, G).
maplist(G, L1, L2, L3, L4, L5, L6) :- '$maplist'(L1, L2, L3, L4, L5, L6, G).
'$maplist'([], [], [], [], [], [], _).
'$maplist'([A|As], [B|Bs], [C|Cs], [D|Ds], [E|Es], [F|Fs], G) :-
    call(G, A, B, C, D, E, F), '$maplist'(As, Bs, Cs, Ds, Es, Fs, G).
maplist(G, L1, L2, L3, L4, L5, L6, L7) :- '$maplist'(L1, L2, L3, L4, L5, L6, L7, G).
'$maplist'([], [], [], [], [], [], [], _).
'$maplist'([A|As], [B|Bs], [C|Cs], [D|Ds], [E|Es], [F|Fs], [H|Hs], G) :-
    call(G, A, B, C, D, E, F, H), '$maplist'(As, Bs, Cs, Ds, Es, Fs, Hs, G).
maplist(G, L1, L2, L3, L4, L5, L6, L7, L8) :- '$maplist'(L1, L2, L3, L4, L5, L6, L7, L8, G).
'$maplist'([], [], [], [], [], [], [], [], _).
'$maplist'([A|As], [B|Bs], [C|Cs], [D|Ds], [E|Es], [F|Fs], [H|Hs], [I|Is], G) :-
    call(G, A, B, C, D, E, F, H, I), '$maplist'(As, Bs, Cs, Ds, Es, Fs, Hs, Is, G).

foldl(G, L, A0, A) :- '$foldl'(L, G, A0, A).
'$foldl'([], _, A, A).
'$foldl'([X|Xs], G, A0, A) :- call(G, X, A0, A1), '$foldl'(Xs, G, A1, A).
foldl(G, L, M, A0, A) :- '$foldl'(L, M, G, A0, A).
'$foldl'([], [], _, A, A).
'$foldl'([X|Xs], [Y|Ys], G, A0, A) :- call(G, X, Y, A0, A1), '$foldl'(Xs, Ys, G, A1, A).

nth0(N, L, X) :- '$nth'(N, 0, L, X, nth0/3).
nth1(N, L, X) :- '$nth'(N, 1, L, X, nth1/3).
nth0(N, L, X, R) :- '$nth'(N, 0, L, X, R, nth0/4).
nth1(N, L, X, R) :- '$nth'(N, 1, L, X, R, nth1/4).

'$check_index'(N, C) :-
    (  var(N) -> true
    ;  \+ integer(N) -> '$throw'(type_error(integer, N), must_be/2)
    ;  N < 0 -> '$throw'(domain_error(not_less_than_zero, N), must_be/2)
    ;  C = _/_
    ).

'$nth'(N, First, L, X, C) :-
    '$check_index'(N, C),
    (  integer(N) -> K is N - First, K >= 0, '$skip'(K, L, [X|_]) ; '$find'(L, First, N, X) ).
'$nth'(N, First, L, X, R, C) :-
    '$check_index'(N, C),
    (  integer(N) -> K is N - First, K >= 0, '$remove'(K, L, X, R) ; '$find'(L, First, N, X, R) ).

'$skip'(0, L, L) :- !.
'$skip'(N, [_|L], R) :- M is N - 1, '$skip'(M, L, R).
'$remove'(0, [X|L], X, L) :- !.
'$remove'(N, [Y|L], X, [Y|R]) :- M is N - 1, '$remove'(M, L, X, R).
'$find'([Y|L], I, N, X) :- '$find_in'(L, Y, I, N, X).
'$find_in'(_, X, N, N, X).
'$find_in'([Y|L], _, I, N, X) :- J is I + 1, '$find_in'(L, Y, J, N, X).
'$find'([X|L], N, N, X, L).
'$find'([Y|L], I, N, X, [Y|R]) :- J is I + 1, '$find'(L, J, N, X, R).

sum_list(L, S) :- '$sum'(L, 0, S).
'$sum'([], S, S).
'$sum'([X|Xs], S0, S) :- S1 is S0 + X, '$sum'(Xs, S1, S).

list_max([X|Xs], M) :- '$max'(Xs, X, M).
'$max'([], M, M).
'$max'([X|Xs], M0, M) :- M1 is max(M0, X), '$max'(Xs, M1, M).
list_min([X|Xs], M) :- '$min'(Xs, X, M).
'$min'([], M, M).
'$min'([X|Xs], M0, M) :- M1 is min(M0, X), '$min'(Xs, M1, M).

% The first occurrence of every element stays, and no variable is bound.
list_to_set(L, S) :- '$to_set'(L, [], S).
'$to_set'([], _, []).
'$to_set'([X|Xs], Seen, S) :-
    ( '$identical_member'(Seen, X) -> S = R ; S = [X|R] ), '$to_set'(Xs, [X|Seen], R).
'$identical_member'([Y|Ys], X) :- ( X == Y -> true ; '$identical_member'(Ys, X) ).

permutation(Xs, Ys) :- '$permutation'(Xs, Ys, Ys).
'$permutation'([], [], []).
'$permutation'([X|Xs], Ys, [_|Bound]) :- '$permutation'(Xs, Zs, Bound), select(X, Ys, Zs).

transpose(Rows, Columns) :- '$transpose'(Rows, Rows, Columns).
'$transpose'([], _, []).
'$transpose'([Row|_], Rows, Columns) :- '$columns'(Row, Rows, Columns).
'$columns'([], _, []).
'$columns'([_|Xs], Rows, [Column|Columns]) :- '$firsts'(Rows, Column, Rests), '$columns'(Xs, Rests, Columns).
'$firsts'([], [], []).
'$firsts'([[X|Xs]|Rows], [X|Column], [Xs|Rests]) :- '$firsts'(Rows, Column, Rests).
"""

BETWEEN = r"""
:- module(between, [between/3, gen_int/1, gen_nat/1, numlist/2, numlist/3, repeat/1]).

between(L, H, X) :-
    '$must_be'(integer, L, must_be/2), '$must_be'(integer, H, must_be/2), '$can_be'(integer, X, can_be/2),
    (  nonvar(X) -> L =< X, X =< H ; L =< H, '$count'(L, H, X) ).

gen_nat(N) :- '$can_be'(integer, N, can_be/2), ( integer(N) -> N >= 0 ; '$from'(0, N) ).
'$from'(N, N).
'$from'(I, N) :- J is I + 1, '$from'(J, N).

gen_int(N) :-
    (  integer(N) -> true ; '$from'(0, I), ( N = I ; I > 0, N is -I ) ).

numlist(H, L) :- numlist(1, H, L).
numlist(L, H, Xs) :-
    '$must_be'(integer, L, must_be/2), '$must_be'(integer, H, must_be/2), '$numlist'(L, H, Xs).
'$numlist'(L, H, Xs) :- ( L > H -> Xs = [] ; Xs = [L|Ys], M is L + 1, '$numlist'(M, H, Ys) ).

repeat(N) :- '$must_be'(integer, N, must_be/2), N > 0, '$count'(1, N, _).
"""

PAIRS = r"""
:- module(pairs, [pairs_keys_values/3, pairs_keys/2, pairs_values/2, group_pairs_by_key/2, map_list_to_pairs/3]).

pairs_keys_values([], [], []).
pairs_keys_values([K-V|Ps], [K|Ks], [V|Vs]) :- pairs_keys_values(Ps, Ks, Vs).

pairs_keys([], []).
pairs_keys([K-_|Ps], [K|Ks]) :- pairs_keys(Ps, Ks).

pairs_values([], []).
pairs_values([_-V|Ps], [V|Vs]) :- pairs_values(Ps, Vs).

group_pairs_by_key([], []).
group_pairs_by_key([K-V|Ps], [K-[V|Vs]|Gs]) :- '$same_key'(Ps, K, Vs, Rest), group_pairs_by_key(Rest, Gs).

'$same_key'([], _, [], []).
'$same_key'([L-V|Ps], K, Vs, Rest) :-
    (  L == K -> Vs = [V|Ws], '$same_key'(Ps, K, Ws, Rest) ; Vs = [], Rest = [L-V|Ps] ).

map_list_to_pairs(G, Xs, Ps) :- '$to_pairs'(Xs, Ps, G).
'$to_pairs'([], [], _).
'$to_pairs'([X|Xs], [K-X|Ps], G) :- call(G, X, K), '$to_pairs'(Xs, Ps, G).
"""

ERROR = r"""
:- module(error, [must_be/2, can_be/2, instantiation_error/0, domain_error/2, type_error/2, representation_error/1,
    resource_error/1, instantiation_error/1, domain_error/3, type_error/3]).

instantiation_error :- '$throw'(instantiation_error, []).
instantiation_error(C) :- '$throw'(instantiation_error, C).
domain_error(D, X) :- '$throw'(domain_error(D, X), []).
domain_error(D, X, C) :- '$throw'(domain_error(D, X), C).
type_error(T, X) :- '$throw'(type_error(T, X), []).
type_error(T, X, C) :- '$throw'(type_error(T, X), C).
representation_error(F) :- '$throw'(representation_error(F), []).
resource_error(R) :- '$throw'(resource_error(R), []).

must_be(T, X) :-
    '$check_type_name'(T),
    (  T == var -> ( var(X) -> true ; '$throw'(uninstantiation_error(X), must_be/2) )
    ;  var(X) -> '$throw'(instantiation_error, must_be/2)
    ;  '$has_type'(T, X, must_be/2),
       (  ( T == list ; T == chars ; T == octet_chars ), '$list_end'(X, End), var(End) ->
          '$throw'(instantiation_error, must_be/2)
       ;  ( T == chars ; T == octet_chars ; T == term ), \+ ground(X) ->
          '$throw'(instantiation_error, must_be/2)
       ;  true
       )
    ).

can_be(T, X) :- '$check_type_name'(T), ( var(X) -> true ; '$has_type'(T, X, can_be/2) ).

'$check_type_name'(T) :-
    (  var(T) -> '$throw'(instantiation_error, must_be/2)
    ;  '$type_name'(T) -> true
    ;  '$throw'(type_error(type, T), must_be/2)
    ).

'$type_name'(type).
'$type_name'(integer).
'$type_name'(atom).
'$type_name'(character).
'$type_name'(in_character).
'$type_name'(octet_character).
'$type_name'(octet_chars).
'$type_name'(chars).
'$type_name'(list).
'$type_name'(var).
'$type_name'(boolean).
'$type_name'(term).
'$type_name'(not_less_than_zero).
'$type_name'(pair).

'$has_type'(type, X, C) :- ( '$type_name'(X) -> true ; '$throw'(type_error(type, X), C) ).
'$has_type'(integer, X, C) :- '$can_be'(integer, X, C).
'$has_type'(atom, X, C) :- '$can_be'(atom, X, C).
'$has_type'(character, X, C) :- ( '$is_character'(X) -> true ; '$throw'(type_error(character, X), C) ).
'$has_type'(in_character, X, C) :-
    ( '$is_character'(X) -> true ; X == end_of_file -> true ; '$throw'(type_error(in_character, X), C) ).
'$has_type'(octet_character, X, C) :-
    '$has_type'(character, X, C), char_code(X, N),
    ( N =< 0xff -> true ; '$throw'(domain_error(octet_character, X), C) ).
'$has_type'(octet_chars, X, C) :- '$has_type'(list, X, C), '$have_type'(X, octet_character, C).
'$has_type'(chars, X, C) :- '$has_type'(list, X, C), '$have_type'(X, character, C).
'$has_type'(list, X, C) :-
    '$list_end'(X, End), ( var(End) -> true ; End == [] -> true ; '$throw'(type_error(list, X), C) ).
'$has_type'(var, _, _) :- fail.
'$has_type'(boolean, X, C) :- ( ( X == true ; X == false ) -> true ; '$throw'(type_error(boolean, X), C) ).
'$has_type'(term, _, _).
'$has_type'(not_less_than_zero, X, C) :-
    '$can_be'(integer, X, C), ( X >= 0 -> true ; '$throw'(domain_error(not_less_than_zero, X), C) ).
'$has_type'(pair, X, C) :- ( X = _-_ -> true ; '$throw'(type_error(pair, X), C) ).

'$have_type'(L, T, C) :-
    (  var(L) -> true
    ;  L = [X|Xs] -> ( var(X) -> true ; '$has_type'(T, X, C) ), '$have_type'(Xs, T, C)
    ;  true
    ).
"""

DCGS = r"""
:- module(dcgs, [op(1105, xfy, '|'), phrase/2, phrase/3, seq//1, seqq//1, ... //0]).

phrase(B, L) :- phrase(B, L, []).

phrase(B, S0, S) :-
    (  var(B) -> '$throw'(instantiation_error, phrase/3)
    ;  \+ callable(B) -> '$throw'(type_error(callable, B), phrase/3)
    ;  '$grammar'(B, S0, S, G), call(G)
    ).

% The goal of a grammar body that is only known at run time.
'$grammar'(B, S0, S, G) :-
    (  var(B) -> G = phrase(B, S0, S)
    ;  '$control'(B, S0, S, C) -> G = C
    ;  callable(B) -> G = call(B, S0, S)
    ;  '$throw'(type_error(callable, B), phrase/3)
    ).

'$control'([], S0, S, S0 = S).
'$control'([X|Xs], S0, S, S0 = L) :- '$terminals'([X|Xs], S, L).
'$control'((A, B), S0, S, (G, H)) :- '$grammar'(A, S0, S1, G), '$grammar'(B, S1, S, H).
'$control'((A ; B), S0, S, (G ; H)) :- '$grammar'(A, S0, S, G), '$grammar'(B, S0, S, H).
'$control'('|'(A, B), S0, S, (G ; H)) :- '$grammar'(A, S0, S, G), '$grammar'(B, S0, S, H).
'$control'((A -> B), S0, S, (G -> H)) :- '$grammar'(A, S0, S1, G), '$grammar'(B, S1, S, H).
'$control'({G}, S0, S, (G, S0 = S)).
'$control'(!, S0, S, (!, S0 = S)).
'$control'(call(C), S0, S, call(C, S0, S)).
'$control'(phrase(B), S0, S, phrase(B, S0, S)).
'$control'(\+ B, _, _, _) :- '$throw'(representation_error(dcg_body), [culprit- (\+ B)]).

'$terminals'(L, S, R) :-
    (  var(L) -> '$throw'(instantiation_error, must_be/2)
    ;  L == [] -> R = S
    ;  L = [X|Xs] -> R = [X|Ys], '$terminals'(Xs, S, Ys)
    ;  '$throw'(type_error(list, L), must_be/2)
    ).

seq(L, S0, S) :- ( var(L), S0 == [] -> L = [], S = [] ; '$seq'(L, S0, S) ).
'$seq'([], S, S).
'$seq'([X|Xs], [X|S0], S) :- seq(Xs, S0, S).

seqq([]) --> [].
seqq([L|Ls]) --> seq(L), seqq(Ls).

...(S0, S) :- ( S0 == [] -> S = [] ; '$any'(S0, S) ).
'$any'(S, S).
'$any'([_|S0], S) :- ...(S0, S).
"""

ISO_EXT = r"""
:- module(iso_ext, [forall/2, succ/2, call_nth/2, countall/2]).

forall(C, A) :- \+ ( call(C), \+ call(A) ).

succ(I, S) :-
    '$can_be_natural'(I), '$can_be_natural'(S),
    (  integer(S) -> S > 0, J is S - 1, I = J
    ;  integer(I) -> S is I + 1
    ;  '$throw'(instantiation_error, succ/2)
    ).

'$can_be_natural'(N) :-
    '$can_be'(integer, N, can_be/2),
    (  integer(N), N < 0 -> '$throw'(domain_error(not_less_than_zero, N), can_be/2) ; true ).

countall(G, N) :-
    '$can_be_natural'(N), '$counter'(0, C),
    (  call(G), '$increment'(C, _), fail ; '$counted'(C, N) ).

call_nth(G, N) :-
    '$can_be_natural'(N), '$counter'(0, C),
    (  integer(N) -> N > 0, call(G), '$increment'(C, N), ! ; call(G), '$increment'(C, N) ).
"""

LIBRARY_FILES = {
    "lists": LISTS, "between": BETWEEN, "pairs": PAIRS, "error": ERROR, "dcgs": DCGS, "iso_ext": ISO_EXT,
}
