"""Floats as text and back, written in Prolog."""

FLOATS = r"""
% The shortest digits that read back as the same float, by the algorithm of Steele and White as Burger
% and Dybvig give it. A big number is a list of its digits to the base 1000000000, the lowest first.
% R / S is the rest of the number, and the neighbors are half of H / S above and L / S below.
'$float_codes'(F, Codes) :-
    (  F < 0.0 -> Codes = [0'-|Rest], G is -F, '$positive_codes'(G, Rest)
    ;  F =:= 0.0 -> Codes = "0.0"
    ;  '$positive_codes'(F, Codes)
    ).

'$positive_codes'(F, Codes) :-
    '$float_parts'(F, M*E),
    (  M =:= 4503599627370496, E > -1074 -> Twice = 2 ; Twice = 1 ),
    '$big'(M, B),
    (  E >= 0 ->
       K is E + Twice, '$shifted'(B, K, R), S is 2 * Twice, '$shifted'([1], E, L)
    ;  N is 2 * Twice, '$times'(B, N, 0, R), D is Twice - E, L = [1]
    ),
    (  Twice =:= 2 -> '$times'(L, 2, 0, H) ; H = L ),
    (  E >= 0 -> S0 = [S] ; '$shifted'([1], D, S0) ),
    Even is 1 - M /\ 1,
    '$bits'(M, 0, Bits), P is (E + Bits - 1) * 30103, Q is P // 100000,
    (  P > 0, P mod 100000 =\= 0 -> K0 is Q + 1 ; K0 = Q ),
    (  K0 >= 0 -> '$scaled'(S0, K0, S1), R1 = R, H1 = H, L1 = L
    ;  J is -K0, S1 = S0, '$scaled'(R, J, R1), '$scaled'(H, J, H1), '$scaled'(L, J, L1)
    ),
    '$plus'(R1, H1, 0, Top), '$big_order'(Top, S1, O),
    (  ( O == (>) ; O == (=), Even =:= 1 ) -> Point is K0 + 1, '$float_digits'(R1, S1, H1, L1, Even, Digits)
    ;  Point = K0, '$tenfold'(R1, H1, L1, R2, H2, L2), '$float_digits'(R2, S1, H2, L2, Even, Digits)
    ),
    '$place_point'(Digits, Point, Codes).

'$tenfold'(A, B, C, D, E, F) :- '$times'(A, 10, 0, D), '$times'(B, 10, 0, E), '$times'(C, 10, 0, F).

'$float_digits'(R0, S, H, L, Even, Digits) :-
    '$divide'(R0, S, 0'0, D, R),
    '$big_order'(R, L, O1), '$plus'(R, H, 0, T), '$big_order'(T, S, O2),
    (  '$within'(O1, <, Even) ->
       (  '$within'(O2, >, Even), '$times'(R, 2, 0, R2), '$big_order'(R2, S, O3), O3 \== (<) -> E is D + 1
       ;  E = D
       ),
       Digits = [E]
    ;  '$within'(O2, >, Even) -> E is D + 1, Digits = [E]
    ;  Digits = [D|Ds], '$tenfold'(R, H, L, R1, H1, L1), '$float_digits'(R1, S, H1, L1, Even, Ds)
    ).

'$within'(O, Wanted, Even) :- ( O == Wanted -> true ; O == (=), Even =:= 1 ).

'$divide'(R0, S, D0, D, R) :-
    '$big_order'(R0, S, O),
    (  O == (<) -> D = D0, R = R0
    ;  '$minus'(R0, S, 0, R1), '$trimmed'(R1, R2), D1 is D0 + 1, '$divide'(R2, S, D1, D, R)
    ).

'$place_point'(Ds, P, Codes) :-
    '$list_size'(Ds, N),
    (  N =< P, P =< 16 -> Z is P - N, '$zeros'(Z, ".0", End), '$joined'(Ds, End, Codes)
    ;  P > 0, P =< 16 -> '$insert_point'(P, Ds, Codes)
    ;  P > -5, P =< 0 -> Z is -P, '$zeros'(Z, Ds, End), '$joined'("0.", End, Codes)
    ;  Ds = [D|Rest], ( Rest == [] -> Fraction = "0" ; Fraction = Rest ),
       X is P - 1, '$text_codes'(X, Exponent),
       '$joined'(Fraction, [0'e|Exponent], End), Codes = [D, 0'.|End]
    ).

'$zeros'(N, End, L) :- ( N =:= 0 -> L = End ; L = [0'0|M], K is N - 1, '$zeros'(K, End, M) ).
'$insert_point'(N, Ds, L) :-
    ( N =:= 0 -> L = [0'.|Ds] ; Ds = [D|Es], L = [D|M], K is N - 1, '$insert_point'(K, Es, M) ).
'$joined'([], L, L).
'$joined'([X|Xs], L, [X|Ys]) :- '$joined'(Xs, L, Ys).

'$bits'(M, N0, N) :- ( M =:= 0 -> N = N0 ; K is M >> 1, N1 is N0 + 1, '$bits'(K, N1, N) ).

'$big'(N, L) :-
    ( N < 1000000000 -> L = [N] ; D is N mod 1000000000, M is N // 1000000000, L = [D|T], '$big'(M, T) ).
'$times'([], _, C, L) :- ( C =:= 0 -> L = [] ; L = [C] ).
'$times'([X|Xs], N, C, [Y|Ys]) :-
    Z is X * N + C, Y is Z mod 1000000000, D is Z // 1000000000, '$times'(Xs, N, D, Ys).
'$shifted'(A, N, B) :-
    (  N >= 30 -> '$times'(A, 1073741824, 0, C), M is N - 30, '$shifted'(C, M, B)
    ;  F is 1 << N, '$times'(A, F, 0, B)
    ).
'$scaled'(A, N, B) :-
    (  N >= 9 -> '$times'(A, 1000000000, 0, C), M is N - 9, '$scaled'(C, M, B)
    ;  F is 10 ^ N, '$times'(A, F, 0, B)
    ).
'$plus'([], B, C, L) :- ( C =:= 0 -> L = B ; '$times'(B, 1, C, L) ).
'$plus'([X|Xs], B, C, [Z|Zs]) :-
    (  B = [Y|Ys] -> true ; Y = 0, Ys = [] ),
    S is X + Y + C, ( S >= 1000000000 -> Z is S - 1000000000, D = 1 ; Z = S, D = 0 ), '$plus'(Xs, Ys, D, Zs).
'$minus'([], _, _, []).
'$minus'([X|Xs], B, C, [Z|Zs]) :-
    (  B = [Y|Ys] -> true ; Y = 0, Ys = [] ),
    S is X - Y - C, ( S < 0 -> Z is S + 1000000000, D = 1 ; Z = S, D = 0 ), '$minus'(Xs, Ys, D, Zs).
% Without zeros at the high end.
'$trimmed'([], []).
'$trimmed'([X|Xs], L) :- '$trimmed'(Xs, Ys), ( X =:= 0, Ys == [] -> L = [] ; L = [X|Ys] ).
'$big_order'(A, B, O) :-
    '$list_size'(A, M), '$list_size'(B, N), '$compare'(M, N, P),
    ( P == (=) -> '$big_order'(A, B, =, O) ; O = P ).
'$big_order'([], [], O, O).
'$big_order'([X|Xs], [Y|Ys], O0, O) :-
    '$compare'(X, Y, P), ( P == (=) -> O1 = O0 ; O1 = P ), '$big_order'(Xs, Ys, O1, O).

% The digits after the point. A number that needs more care than one exact division stops the program.
'$read_fraction'(L, I, N) :-
    L = [X|_], '$digit'(X, 10, _), '$fraction_digits'(L, 0, Places, Digits, Rest),
    (  Rest = [E|Es], ( E =:= 0'e -> true ; E =:= 0'E ), '$exponent'(Es, Exponent) -> true
    ;  Rest == [], Exponent = 0
    ),
    '$integer_digits'(I, Digits, All), '$digits'(All, 10, 0, M, []),
    K is Exponent - Places,
    (  M < 9007199254740992, K >= -22, K =< 22 ->
       '$power_of_ten'(K, P), ( K < 0 -> N is M / P ; N is M * P )
    ;  M =:= 0 -> N = 0.0
    ;  '$stop_reading'
    ).

'$fraction_digits'(L, N0, N, Ds, Rest) :-
    (  L = [X|M], '$digit'(X, 10, _) -> Ds = [X|Es], N1 is N0 + 1, '$fraction_digits'(M, N1, N, Es, Rest)
    ;  N = N0, Ds = [], Rest = L
    ).
'$integer_digits'([X|Xs], Ds, L) :-
    ( X =:= 0'. -> L = Ds ; X =:= 0'_ -> '$integer_digits'(Xs, Ds, L) ; L = [X|M], '$integer_digits'(Xs, Ds, M) ).
'$exponent'([X|L], E) :-
    (  X =:= 0'- -> L = [_|_], '$digits'(L, 10, 0, F, []), E is -F
    ;  X =:= 0'+ -> L = [_|_], '$digits'(L, 10, 0, E, [])
    ;  '$digits'([X|L], 10, 0, E, [])
    ).
'$power_of_ten'(K, P) :- N is abs(K), '$power_of_ten'(N, 1.0, P).
'$power_of_ten'(N, P0, P) :- ( N =:= 0 -> P = P0 ; P1 is P0 * 10.0, M is N - 1, '$power_of_ten'(M, P1, P) ).
"""
