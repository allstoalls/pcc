"""Prolog programs compiled and run natively.

Expected results follow ISO/IEC 13211-1 and Scryer Prolog 0.10. Every program
runs twice in one process that counts each allocation, so `growth` proves that
backtracking, cuts and errors give everything back.
"""
import pytest

from pcc.frontends.prolog.lowering import compile_source
from pcc.frontends.source_tree import SourceError
from tests.functional.execution import HOST, UNAVAILABLE, execute

native = pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
# Compile diagnostics even where the native execution fixture is unavailable.
TARGETS = ("x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc", "aarch64-unknown-linux-gnu")
LIBRARIES = "".join(f":- use_module(library({name})).\n" for name in (
    "lists", "between", "pairs", "dcgs", "iso_ext", "error"))


def run(directory, text, status=0):
    outcome = execute(compile_source(text, "test.pl", HOST), directory, rounds=2)
    assert outcome.status == status, (outcome.output, outcome.errors)
    if status == 0:
        assert outcome.growth == (0, 0), outcome.output
        length = len(outcome.output) // 2
        assert outcome.output[:length] == outcome.output[length:]
        return outcome.output[:length].splitlines()
    return outcome


def check(directory, program, cases):
    """Run goals in one process and compare the line that each prints.

    A case is (goal, template, solutions), or (goal, answer) where the answer is
    yes, no, or the error term.
    """
    text = [LIBRARIES, program, """
        answer(G) :- catch(( G -> write(yes) ; write(no) ), E, writeq(E)), nl.
    """]
    for case in cases:
        goal = f"findall({case[1]}, ({case[0]}), L), writeq(L), nl" if len(case) == 3 else f"answer(({case[0]}))"
        text.append(f":- initialization(({goal})).\n")
    lines = run(directory, "".join(text))
    assert len(lines) == len(cases)
    assert {case[0]: line for case, line in zip(cases, lines)} == {case[0]: case[-1] for case in cases}


CLAUSES = """
p(1). p(2). p(3).
cut_after(X) :- p(X), X > 1, !.
cut_after(9).
cut_inside(X) :- ( X = 1 ; X = 2, ! ; X = 3 ).
cut_inside(4).
cut_then(X) :- p(X), ( X =:= 1 -> fail ; ! ).
cut_then(6).
cut_in_condition(X) :- ( p(X), ! -> true ; X = z ).
cut_in_condition(8).
cut_in_not(X) :- \\+ ( p(X), !, fail ), X = n.
cut_in_not(7).
cut_in_call(X) :- call(( p(X), ! )).
cut_in_call(5).
cut_in_variable(X) :- G = ( p(X), ! ), call(G).
cut_in_variable(6).
cut_in_catch(X) :- catch(( p(X), ! ), _, true).
cut_in_catch(4).
size(X, S) :- ( X > 2 -> S = big ; X > 1 -> S = mid ; S = small ).
no_else(X) :- p(X), ( X > 1 -> true ).
either(X, Y) :- ( X = 1, Y = a ; Y = b ), ( Y == a -> true ; X = 2 ).
twice(X) :- p(X), ( true ; true ), \\+ \\+ X = 2.
kind([H|T], H, T).
kind(f(X, Y), Y, X).
kind(1.5, float, number).
kind([], empty, list).
kind(X, X, any).
self(X) :- X = f(A, B, A), A = 1, B = g(A).
same(f(X, X)).
many(A, B, C, D, E, F, G, H, I, J) :- p(A), B = A, many(J, I, H, G, F, E, D, C, B).
many(j, i, h, g, f, e, d, c, _).
later(X, Y) :- catch(p(X), _, true), X > 1, Y = X, !.
"""


@native
def test_clauses_and_control(tmp_path):
    check(tmp_path, CLAUSES, [
        ("p(X)", "X", "[1,2,3]"),
        ("p(X), p(Y), X < Y", "X-Y", "[1-2,1-3,2-3]"),
        ("cut_after(X)", "X", "[2]"),
        ("cut_inside(X)", "X", "[1,2]"),
        ("cut_then(X)", "X", "[2]"),
        ("cut_in_condition(X)", "X", "[1,8]"),
        ("cut_in_not(X)", "X", "[7]"),
        ("cut_in_call(X)", "X", "[1,5]"),
        ("cut_in_variable(X)", "X", "[1,6]"),
        ("cut_in_catch(X)", "X", "[1,4]"),
        ("p(X), size(X, S)", "S", "[small,mid,big]"),
        ("no_else(X)", "X", "[2,3]"),
        ("either(X, Y)", "X-Y", "[1-a,2-b]"),
        ("twice(X)", "X", "[2,2]"),
        ("once(p(X))", "X", "[1]"),
        ("p(X), once((p(Y), Y > X))", "X-Y", "[1-2,2-3]"),
        ("kind([1,2], A, B)", "A/B", "[1/[2],[1,2]/any]"),
        ("kind(f(1,2), A, B)", "A/B", "[2/1,f(1,2)/any]"),
        ("kind(1.5, A, B)", "A/B", "[float/number,1.5/any]"),
        ("kind([], _, list)", "x", "[x]"),
        ("self(X)", "X", "[f(1,g(1),1)]"),
        ("same(f(A,B)), A = 3", "B", "[3]"),
        ("same(f(1,2))", "x", "[]"),
        ("many(A, B, c, d, e, f, g, h, i, j)", "A-B", "[1-1,2-2,3-3]"),
        ("later(X, Y)", "X-Y", "[2-2]"),
        ("catch(member(M, [1,2,3]), _, true), M > 2", "M", "[3]"),
        ("catch((member(M, [1,2,3]), M > 1, throw(b(M))), b(X), M = f(X))", "M", "[f(2)]"),
        ("catch(catch(throw(a), b, X = 1), a, X = 2)", "X", "[2]"),
        ("catch(catch(throw(a), a, throw(c)), c, X = 3)", "X", "[3]"),
        ("catch((X = 1, throw(e)), e, (var(X), X = 4))", "X", "[4]"),
        ("p(X), G = (X > 1, Y = X ; Y = 0), call(G)", "X-Y", "[1-0,2-2,2-0,3-3,3-0]"),
        ("G = (fail -> X = 1 ; X = 2), G", "X", "[2]"),
        ("G = (p(X), Y), Y = !, G", "X", "[1]"),
        ("Y = 0, G = (p(X), Z), (Z = !, G)", "X-Y", "[1-0]"),
        ("call((p(X), X > 1 ; X = 0))", "X", "[2,3,0]"),
        ("catch(true, _, true), X = 1", "X", "[1]"),
        ("p(X) ; X = 4 ; fail ; \\+ fail, X = 5", "X", "[1,2,3,4,5]"),
    ])


@native
def test_terms_errors_and_arithmetic(tmp_path):
    check(tmp_path, "p(1).\np(2).\n", [
        ("X is 7 // -2, Y is -7 mod 3, Z is -7 rem 3, W is -7 div 2", "X/Y/Z/W", "[-3/2/ -1/ -4]"),
        ("X is 7 / 2, Y is 4 / 2, Z is max(1, 1.0)", "X/Y/Z", "[3.5/2.0/1.0]"),
        ("X is 2 ^ 61, Y is -(2 ^ 61) - 2 ^ 61, Z is (1 << 10) \\/ 5, W is \\ 5", "X/Y/Z/W",
         "[2305843009213693952/ -4611686018427387904/1029/ -6]"),
        ("X is truncate(-2.5), Y is round(2.5), Z is floor(-0.5), W is ceiling(0.5)", "X/Y/Z/W", "[-2/3/ -1/1]"),
        ("X is 0.1 + 0.2, Y is 1.0e10 * 1.0e12, Z is 5.0e-324, W is -0.0", "X/Y/Z/W",
         "[0.30000000000000004/1.0e22/5.0e-324/0.0]"),
        ("E = 1 + 2, X is E * 3", "X", "[9]"),
        ("E = sqrt(9), X is E + sqrt(4)", "X", "[5.0]"),
        ("X is sqrt(-1)", "error(evaluation_error(undefined),(is)/2)"),
        ("X is foo + 1", "error(type_error(evaluable,foo/0),(is)/2)"),
        ("X is _ + 1", "error(instantiation_error,(is)/2)"),
        ("X is 1 // 0", "error(evaluation_error(zero_divisor),(//)/2)"),
        ("X is 1.5 // 2", "error(type_error(integer,1.5),(//)/2)"),
        ("X is 3 ^ -1", "error(type_error(float,3),(^)/2)"),
        ("1 =:= 1.0, 1 \\== 1.0, 1.0 @< 1, _ @< 1.0, 9 @< a, a @< ab, b @< f(a), g(b) @< f(a, b)", "yes"),
        ("compare(O, f(1, a), f(1, b)), O = (<)", "yes"),
        ("compare(foo, 1, 1)", "error(domain_error(order,foo),compare/3)"),
        ("f(X, b) \\= f(a, Y), X = Y", "no"),
        ("undefined(1)", "error(existence_error(procedure,undefined/1),undefined/1)"),
        ("call(1)", "error(type_error(callable,1),call/1)"),
        ("call((fail, 1))", "error(type_error(callable,(fail,1)),call/1)"),
        ("call(_)", "error(instantiation_error,call/1)"),
        ("throw(_)", "error(instantiation_error,throw/1)"),
        ("functor(f(a, b), N, A), N == f, A == 2, functor(T, g, 2), arg(2, T, x), T = g(y, x)", "yes"),
        ("functor(_, foo, -1)", "error(domain_error(not_less_than_zero,-1),functor/3)"),
        ("functor(_, foo(a), 1)", "error(type_error(atomic,foo(a)),functor/3)"),
        ("arg(_, f(a), _)", "error(instantiation_error,arg/3)"),
        ("arg(1, a, _)", "error(type_error(compound,a),arg/3)"),
        ("f(a, B) =.. [F|As], F == f, As == [a, B], T =.. [g, 1], T == g(1), a =.. [a]", "yes"),
        ("_ =.. [f(a), b]", "error(type_error(atom,f(a)),(=..)/2)"),
        ("_ =.. [_|_]", "error(instantiation_error,(=..)/2)"),
        ("copy_term(f(X, Y, X), f(A, B, C)), A == C, A \\== B, A \\== X", "yes"),
        ("term_variables(f(X, g(Y), X), L), L == [X, Y], ground(f(a)), \\+ ground(L)", "yes"),
        ("atom_length(ab, 2), atom_length('', 0), atom_length('\u00fc\u4e2d', 2)", "yes"),
        ("atom_length(1, _)", "error(type_error(atom,1),atom_length/2)"),
        ("atom_codes(X, [0'a, 0'b])", "X", "[ab]"),
        ("atom_codes(_, [0'a|_])", "error(instantiation_error,atom_codes/2)"),
        ("atom_chars(X, [a, 1])", "error(type_error(character,1),atom_chars/2)"),
        ("atom_chars(hello, [H|T]), atom_chars(X, T), X == ello, H == h", "yes"),
        ("char_code(X, 0'x), char_code(y, Y)", "X-Y", "[x-121]"),
        ("put_char(a), put_code(0'b), put_char(' ')", "ab yes"),
        ("put_char(ab)", "error(type_error(character,ab),put_char/2)"),
        ("X is [1]", "error(type_error(evaluable,'.'/2),(is)/2)"),
        ("atom_concat(X, Y, abc)", "X+Y", "[''+abc,a+bc,ab+c,abc+'']"),
        ("atom_concat(abc, X, abcde), atom_concat(Y, de, abcde)", "X-Y", "[de-abc]"),
        ("sub_atom(abcab, B, 2, _, ab)", "B", "[0,3]"),
        ("sub_atom(abc, B, L, 0, S)", "B/L/S", "[0/3/abc,1/2/bc,2/1/c,3/0/'']"),
        ("number_codes(X, [0' , 0'-, 0'1, 0'2]), number_chars(Y, \"0x1F\"), number_chars(1.5, C)", "X/Y/C",
         "[-12/31/['1','.','5']]"),
        ("number_chars(X, \"3x\")", "error(syntax_error(illegal_number),number_chars/2)"),
        ("number_chars(X, \"12.25e1\")", "X", "[122.5]"),
        ("subsumes_term(f(_), f(a)), \\+ subsumes_term(f(a), f(_)), \\+ subsumes_term(f(X, X), f(_, _))", "yes"),
        ("unify_with_occurs_check(X, f(X))", "no"),
        ("sort([c, a, 1, b, a, 2.0, f(x), \"s\"], L)", "L", "[[2.0,1,a,b,c,f(x),[s]]]"),
        ("keysort([b-1, a-2, b-0, a-1], L)", "L", "[[a-2,a-1,b-1,b-0]]"),
        ("keysort([a], _)", "error(type_error(pair,a),keysort/2)"),
        ("findall(X, p(X), [1|foo])", "error(type_error(list,[1|foo]),findall/3)"),
        ("bagof(X-Z, (p(X), Y = Z), [_, _])", "yes"),
        ("bagof(X, member(X-Y, [1-a, 2-b, 3-a]), L)", "Y-L", "[a-[1,3],b-[2]]"),
        ("setof(Y, X^member(X-Y, [1-b, 2-a, 3-b]), L)", "L", "[[a,b]]"),
        ("bagof(X, fail, _)", "no"),
        ("current_op(P, T, mod)", "P-T", "[400-yfx]"),
        ("op(1201, xfx, foo)", "error(domain_error(operator_priority,1201),op/3)"),
        ("halt(a)", "error(type_error(integer,a),halt/1)"),
    ])


WRITTEN = """
(a:-b,c;d->e) | a:-b,c;d->e
[(a:-b),(c,d)] | [(a:-b),(c,d)]
f((a,b),c,:-,-) | f((a,b),c,:-,-)
1+2*3-(4-5) | 1+2*3-(4-5)
2^3^4-(2^3)^4 | 2^3^4-(2^3)^4
(a:b):c:d | (a:b):c:d
- (1) | - (1)
-(-(1)) | - - (1)
- a | -a
-(-(a)) | - -a
-(1^2) | - (1^2)
-((a,b)) | - (a,b)
- (1.0) | - (1.0)
(-1)^2 | -1^2
1 - (-1) | 1- -1
1 - (-(1)) | 1- - (1)
-(-) | - (-)
\\+ (-) | \\+ (-)
(-)-(-) | (-)-(-)
[-,+] | [-,+]
\\+ (a,b) | \\+ (a,b)
\\+ \\+a | \\+ \\+a
(:- a) | :-a
a=(\\+b) | a=(\\+b)
X is (-), X = b | b is (-)
{a,b} | {a,b}
[a,b|c] | [a,b|c]
'hello world' | 'hello world'
[] | []
'[]' | []
{} | {}
'\\n\\t\\\\' | '\\n\\t\\\\'
'' | ''
'\\x1\\ ' | '\\x1\\ '
'A' | 'A'
aB_1 | aB_1
'\u00fcn\u00ef' | \u00fcn\u00ef
'\u00dcb' | '\u00dcb'
'/*' | '/*'
// | //
; | ;
! | !
f(',','|') | f(',','|')
','(a) | ','(a)
"abc" | [a,b,c]
'$VAR'(0) | A
'$VAR'(27) | B1
'$VAR'(-1) | '$VAR'(-1)
'$VAR'(x) | '$VAR'(x)
f(A,B,A) = f(1,x,_) | f(1,x,1)=f(1,x,1)
0.1 | 0.1
1.0e100 | 1.0e100
1.0e-7 | 1.0e-7
123456789.0 | 123456789.0
100000000000000000.0 | 1.0e17
1.7976931348623157e308 | 1.7976931348623157e308
-(2)+3 | - (2)+3
"""


@native
def test_writing(tmp_path):
    cases = [line.split(" | ") for line in WRITTEN.strip().splitlines()]
    special = {"X is (-), X = b": "T = (X is (-)), X = b", "f(A,B,A) = f(1,x,_)": "T = (f(A,B,A) = f(1,x,_)), T"}
    text = [":- op(700, xfx, ===>).\n:- op(200, xfy, 'odd name').\n"]
    for term, _ in cases:
        text.append(f":- initialization(({special.get(term, f'T = ({term})')}, writeq(T), nl)).\n")
    text.append(""":- initialization(( write(['A b'|"c"]), nl, print('A b'), nl, write_canonical(['A',1+b]), nl )).
        :- initialization(( writeq((a===>b)), nl, op(0, xfx, ===>), writeq(===>(a, b)), nl )).
        :- initialization(( writeq('odd name'('odd name'(1, a:-b), 2)), nl )).
        :- initialization(( T = f(X, Y, X), writeq(X), nl, writeq(T), nl, Y = 1 )).
    """.replace("a:-b", "(a:-b)"))
    lines = run(tmp_path, "".join(text))
    assert dict(zip((term for term, _ in cases), lines)) == {
        term: text for term, text in cases}
    more = lines[len(cases):]
    assert more[:6] == ["[A b,c]", "'A b'", "'.'('A','.'(+(1,b),[]))", "a===>b", "===>(a,b)",
                        "(1'odd name' (a:-b))'odd name'2"]
    assert more[6].startswith("_") and more[7] == f"f({more[6]},{more[7].split(',')[1]},{more[6]})"


LOOPS = """
:- use_module(library(lists)).
:- use_module(library(between)).
:- initialization(main).
count(0).
count(N) :- N > 0, M is N - 1, count(M).
until(N) :- N =:= 0, !.
until(N) :- p(N), !, M is N - 1, until(M).
leaving(0).
leaving(N) :- N > 0, p(N), M is N - 1, leaving(M).
p(_).
p(_).
sum([], S, S).
sum([X|Xs], S0, S) :- S1 is S0 + X, sum(Xs, S1, S).
length_of([], 0).
length_of([_|L], N) :- length_of(L, M), N is M + 1.
wrap(0, z) :- !.
wrap(N, s(T)) :- M is N - 1, wrap(M, T).
queens(N, Qs) :- numlist(N, Ns), place(Ns, [], Qs).
place([], Qs, Qs).
place(Free, Safe, Qs) :- select(Q, Free, Rest), \\+ attacked(Q, 1, Safe), place(Rest, [Q|Safe], Qs).
attacked(Q, N, [Y|_]) :- ( Q is Y + N ; Q is Y - N ).
attacked(Q, N, [_|Ys]) :- M is N + 1, attacked(Q, M, Ys).
main :-
    count(1000000), write(counted), nl,
    until(200000), write(until), nl, leaving(5000), !, write(left), nl,
    numlist(1, 20000, L), sum(L, 0, S), write(S), nl, length_of(L, N), write(N), nl,
    wrap(20000, T), copy_term(T, U), ( T == U, T = U -> write(same) ; write(other) ), nl,
    ( between(1, 100000, X), X >= 100000 -> write(X) ; true ), nl,
    queens(8, Qs), write(Qs), nl,
    findall(Q, queens(6, Q), All), write(All), nl,
    catch(deep(20000), E, true), write(E), nl.
deep(0) :- throw(bottom).
deep(N) :- M is N - 1, deep(M), write(never).
"""


@native
def test_long_loops_and_search(tmp_path):
    """A loop keeps nothing, and neither calls nor choice points use the native stack."""
    assert run(tmp_path, LOOPS) == [
        "counted", "until", "left", "200010000", "20000", "same", "100000", "[4,2,7,3,6,8,5,1]",
        "[[5,3,1,6,4,2],[4,1,5,2,6,3],[3,6,2,5,1,4],[2,4,6,1,3,5]]", "bottom"]


GRAMMAR = """
digits([D|Ds]) --> digit(D), digits(Ds).
digits([D]) --> digit(D).
digit(D) --> [D], { D @>= '0', D @=< '9' }.
greeting --> [hello], name.
name --> [world] ; [prolog].
sum(X) --> number(X0), sum_rest(X0, X).
sum_rest(X0, X) --> "+", !, number(Y), { X1 is X0 + Y }, sum_rest(X1, X).
sum_rest(X, X) --> [].
number(N) --> digits(Ds), { number_chars(N, Ds) }.
as --> "a", as | [].
swap, [B, A] --> [A, B].
add(A, B, C) :- C is A + B.
"""


@native
def test_libraries_and_grammars(tmp_path):
    check(tmp_path, GRAMMAR, [
        ("append(X, Y, [1, 2])", "X+Y", "[[]+[1,2],[1]+[2],[1,2]+[]]"),
        ("append([[1], [2, 3], []], L)", "L", "[[1,2,3]]"),
        ("member(X, [a, b])", "X", "[a,b]"),
        ("memberchk(b, [a, b, b]), \\+ memberchk(c, [a])", "yes"),
        ("select(X, [a, b, c], R)", "X/R", "[a/[b,c],b/[a,c],c/[a,b]]"),
        ("permutation([1, 2, 3], P)", "P", "[[1,2,3],[2,1,3],[2,3,1],[1,3,2],[3,1,2],[3,2,1]]"),
        ("reverse([1, 2, 3], L), length(L, N), nth0(0, L, A), nth1(1, L, B), sum_list(L, S)", "L/N/A/B/S",
         "[[3,2,1]/3/3/3/6]"),
        ("nth0(N, [a, b], X)", "N-X", "[0-a,1-b]"),
        ("length(L, 2), L = [a|T], T = [b|_]", "L", "[[a,b]]"),
        ("length(_, -1)", "error(domain_error(not_less_than_zero,-1),length/2)"),
        ("length([a|L], L)", "error(resource_error(finite_memory),length/2)"),
        ("list_to_set([a, b, a], S), list_max([1, 3, 2], M), transpose([[1, 2], [3, 4]], T)", "S/M/T",
         "[[a,b]/3/[[1,3],[2,4]]]"),
        ("maplist(add(1), [1, 2], L), foldl(add, L, 0, S), maplist(add, [1], [2], [T])", "L/S/T", "[[2,3]/5/3]"),
        ("between(1, 4, X)", "X", "[1,2,3,4]"),
        ("between(1, a, _)", "error(type_error(integer,a),must_be/2)"),
        ("pairs_keys_values(P, [b, a, b], [1, 2, 3]), keysort(P, Q), group_pairs_by_key(Q, G)", "G",
         "[[a-[2],b-[1,3]]]"),
        ("forall(member(X, [1, 2]), X > 0), succ(X, 4), succ(X, Y)", "X-Y", "[3-4]"),
        ("countall(member(_, [a, b]), N), call_nth(member(X, [a, b, c]), 2)", "N-X", "[2-b]"),
        ("must_be(integer, a)", "error(type_error(integer,a),must_be/2)"),
        ("phrase(digits(Ds), \"123\")", "Ds", "[['1','2','3']]"),
        ("phrase(greeting, [hello, prolog]), \\+ phrase(greeting, [hello, x])", "yes"),
        ("phrase(sum(X), \"1+22+3\")", "X", "[26]"),
        ("phrase((as, \"b\"), \"aab\", R)", "R", "[[]]"),
        ("phrase(swap, [1, 2, 3], R)", "R", "[[2,1,3]]"),
        ("G = (as, seq(R)), phrase(G, \"ab\")", "R", "[[b],[a,b]]"),
        ("phrase((..., [X], ...), [a, b])", "X", "[a,b]"),
        ("G = lists:append(X), call(G, [b], [a, b])", "X", "[[a]]"),
        ("atom_codes(A, [0'a, 0'd, 0'd]), G =.. [A, 1, 2, X], G", "X", "[3]"),
    ])


DATABASE = """
:- dynamic(counter/1).
:- dynamic(fact/2).
:- dynamic(nothing/0).
counter(0).
fact(a, 1).
fact(b, 2).
fact(X, Y) :- Y = X, X = z, !.
fact(c, 3).
fixed(1).
increment :- retract(counter(N)), M is N + 1, assertz(counter(M)).
times(0, _) :- !.
times(N, G) :- call(G), M is N - 1, times(M, G).
queue(0) :- !.
queue(N) :- retract(q(X)), Y is X + 1, assertz(q(Y)), M is N - 1, queue(M).
"""


@native
def test_dynamic_database(tmp_path):
    check(tmp_path, DATABASE, [
        ("times(1000, increment), counter(N)", "N", "[1000]"),
        ("fact(X, Y)", "X-Y", "[a-1,b-2,z-z]"),
        ("nothing", "no"),
        ("added", "error(existence_error(procedure,added/0),added/0)"),
        ("assertz(added), added", "yes"),
        # A call sees the clauses that were there when it began.
        ("fact(X, _), assertz(fact(X, new)), X == a", "X", "[a]"),
        ("fact(a, Y)", "Y", "[1,new]"),
        ("retract(fact(a, Y))", "Y", "[1,new]"),
        ("fact(a, _)", "no"),
        ("retract(fact(none, _))", "no"),
        ("assertz(fixed(2))", "error(permission_error(modify,static_procedure,fixed/1),assertz/1)"),
        ("asserta((atom(_) :- true))", "error(permission_error(modify,static_procedure,atom/1),asserta/1)"),
        ("assertz((foo :- 4))", "error(type_error(callable,4),assertz/1)"),
        ("assertz(_)", "error(instantiation_error,assertz/1)"),
        ("clause(fixed(_), _)", "error(permission_error(access,private_procedure,fixed/1),clause/2)"),
        ("assertz((sq(X, Y) :- Y is X * X)), sq(3, N)", "N", "[9]"),
        ("asserta(sq(0, zero)), sq(0, N)", "N", "[zero,0]"),
        ("clause(sq(3, 9), B)", "B", "[9 is 3*3]"),
        ("assertz((big(X) :- sq(X, Y), ( Y > 10 -> true ; fail ))), member(X, [1, 5]), big(X)", "X", "[5]"),
        ("retractall(sq(_, _)), sq(1, _)", "no"),
        ("assertz(q(0)), assertz(q(10)), once(queue(1000)), q(X)", "X", "[500,510]"),
        ("assertz((cut(X) :- member(X, [1, 2]), !)), assertz(cut(3)), cut(X)", "X", "[1]"),
    ])


@native
@pytest.mark.parametrize("program, status, output, errors", [
    (":- write(first), nl. p(X) :- atom_length(X, _). :- initialization(( write(b), p(_) )). :- write(second).",
     2, "first\nsecondb", "uncaught error: error(instantiation_error,atom_length/2)\n"),
    (":- initialization(fail). :- initialization((write(next), nl)). :- fail.",
     1, "next\n", "test.pl:1:67: the goal of the directive failed\ntest.pl:1:19: the initialization goal failed\n"),
    ("""f(0, 1). f(N, F) :- N > 0, M is N - 1, f(M, G), F is N * G.
        :- f(19, F), write(F), nl, catch(f(21, G), _, true), write(G).""",
     2, "121645100408832000\n", "pcc: an integer needs more than 63 bits\n"),
    (":- write(a), nl, catch(halt(7), _, true), write(b).", 7, "a\n", ""),
    (":- atom_codes(A, [0'n, 0'l]), call(A).", 2, "",
     "pcc: this goal is not supported, or it was made from text and no term of the program names it: nl/0\n"),
], ids=["uncaught", "failed", "overflow", "halt", "unnamed"])
def test_programs_that_stop(tmp_path, program, status, output, errors):
    outcome = execute(compile_source(program, "test.pl", HOST), tmp_path)
    assert (outcome.status, outcome.output, outcome.errors) == (status, output, errors)


@pytest.mark.parametrize("program, code, column", [
    ("p :- open(f, read, _).", "streams", 6),
    ("p :- q, ( read(X) -> r(X) ; true ).", "read-term", 11),
    ("p(X) :- X is 2 ** 3.", "float-functions", 16),
    ("p(X) :- X is 1 rdiv 2.", "rationals", 16),
    ("p(X) :- X = 5000000000000000000000.", "big-integers", 13),
    (":- use_module(library(iso_ext)). p :- setup_call_cleanup(q, r, s).", "library-predicate", 39),
    (":- use_module(library(iso_ext), [call_cleanup/2]).", "library-predicate", 46),
    ("p :- current_prolog_flag(bounded, _).", "prolog-flags", 6),
    (":- use_module(library(clpz)).", "library", 4),
    (":- use_module('other').", "imported-file", 4),
    (":- table(p/1).", "tabling", 4),
    ("q. term_expansion(p, q). p.", "goal-expansion", 4),
    (":- multifile(p/1).", "multifile", 4),
    (":- set_prolog_flag(occurs_check, true).", "occurs-check-flag", 4),
    (":- p. p.", "directive-before-definition", 4),
    (":- dynamic(p/0). p :- q. :- p. q.", "directive-before-definition", 29),
    ("p :- '$cpu_now'(_).", "internal-predicate", 6),
    (":- dynamic(p/0). p :- q, open(f, read, _).", "streams", 26),
    ("lists:p.", "qualified-clause", 6),
])
@pytest.mark.parametrize("target", TARGETS)
def test_what_is_not_supported_is_refused(program, code, column, target):
    with pytest.raises(SourceError) as caught:
        compile_source(program, "test.pl", target)
    assert (caught.value.code, caught.value.position.column) == ("prolog.unsupported." + code, column)


@pytest.mark.parametrize("program", [
    "atom(x).", "p(1). q. p(2).", "p(1). :- dynamic(p/1).", "[p].", "3 :- true.",
    ":- use_module(library(lists), [none/3]).", ":- dynamic(append).",
])
@pytest.mark.parametrize("target", TARGETS)
def test_wrong_programs_are_refused(program, target):
    with pytest.raises(SourceError):
        compile_source(program, "test.pl", target)


@pytest.mark.parametrize("target", TARGETS)
def test_predicates_with_many_arguments_compile_for_every_target(target):
    text = CLAUSES + ":- use_module(library(lists)).\n:- many(A, B, c, d, e, f, g, h, i, j), write(A-B)."
    assert "@run(" in str(compile_source(text, "test.pl", target))
