"""Programs of the functional layer on the runtime of pcc.

The tests of each language also run on the runtime when PCC_RUNTIME_ARCHIVE
names one. Here are the programs whose results depend on it: cycles that a
program drops have to go, whatever language made them, and what is in use has to
stay, however often the runtime collects.
"""
import pytest

from pcc.frontends.haskell.programs import elaborate as haskell
from pcc.frontends.ocaml.structures import elaborate as ocaml
from pcc.frontends.prolog.lowering import compile_source as prolog
from pcc.frontends.scheme.programs import elaborate as scheme
from pcc.frontends.typescript.lowering import compile_source as typescript
from pcc.ir.functional import compile_program
from tests.functional.execution import HOST, UNAVAILABLE, link_with_runtime, run_on_runtime, runtime_archive

on_runtime = pytest.mark.pcc_gate(unavailable=UNAVAILABLE, probe=lambda: runtime_archive() is not None)
SCHEME = """
(define (range n) (let loop ((i n) (l '())) (if (= i 0) l (loop (- i 1) (cons i l)))))
(define (total l) (if (null? l) 0 (+ (car l) (total (cdr l)))))
(define used (range 500))
(define (ring n) (let ((p (list n n n)) (v (make-vector 5 0)))
  (set-cdr! (cddr p) p) (vector-set! v 3 v) (vector-set! v 4 p) (car p)))
(define (rings n sum) (if (= n 0) sum (rings (- n 1) (+ sum (ring 1)))))
(display (rings 5000 0)) (display " ") (display (total used)) (newline)
"""
OCAML = """
type node = { mutable next : node option; value : int }
let used = List.init 500 (fun i -> { next = None; value = i })
let ring i = let a = { next = None; value = i } in
  let b = { next = Some a; value = 1 } in a.next <- Some b; b.value
let rec rings n sum = if n = 0 then sum else rings (n - 1) (sum + ring n)
let () = Printf.printf "%d %d\\n" (rings 5000 0) (List.fold_left (fun s x -> s + x.value + 1) 0 used)
"""
TYPESCRIPT = """
class Node { next: Node | null = null; seen: Node[] = []; constructor(public value: number) {} }
const used: Node[] = [];
for (let i = 1; i <= 500; i++) used.push(new Node(i));
let sum = 0;
for (let i = 0; i < 5000; i++) {
  const a = new Node(1), b = new Node(i); a.next = b; b.next = a; b.seen.push(a, b);
  const call = () => call ? a.value : 0; sum += call();
}
console.log(sum + " " + used.reduce((s, x) => s + x.value, 0));
"""
HASKELL = """
ring :: Int -> Int
ring n = let xs = n : ys; ys = 1 : xs in xs !! 3
main :: IO ()
main = do
  let used = [1 .. 500] :: [Int]
  putStrLn (show (length used) ++ " " ++ show (sum (map ring [1 .. 5000])) ++ " " ++ show (sum used))
"""
PROLOG = """
used(L) :- numlist(1, 500, L).
count(0) :- !.
count(N) :- X = f(N, Y), Y = g(X0), X0 = N, arg(1, X, N), M is N - 1, count(M).
:- use_module(library(between)).
:- use_module(library(lists)).
:- initialization((used(L), count(5000), sum_list(L, S), write(S), nl)).
"""


def layer(elaborate, name):
    return lambda text: compile_program(elaborate(text, name), HOST)


#: What compiles the program, the program, what it prints, and whether it drops cycles.
PROGRAMS = {
    "scheme": (layer(scheme, "a.ss"), SCHEME, "5000 125250\n", True),
    "ocaml": (layer(ocaml, "a.ml"), OCAML, "5000 125250\n", True),
    "typescript": (lambda text: typescript(text, "a.ts", HOST), TYPESCRIPT, "5000 125250\n", True),
    "haskell": (layer(haskell, "a.hs"), HASKELL, "500 5000 125250\n", True),
    "prolog": (lambda text: prolog(text, "a.pl", HOST), PROLOG, "125250\n", False),
}


@on_runtime
@pytest.mark.parametrize("threshold", [0, 50, 2000])
@pytest.mark.parametrize("language", PROGRAMS)
def test_dropped_cycles_go_and_used_objects_stay(language, threshold, tmp_path):
    build, text, printed, cyclic = PROGRAMS[language]
    command = link_with_runtime(build(text), tmp_path, runtime_archive())
    outcome = run_on_runtime(command, threshold, tmp_path, rounds=2, timeout=60)
    assert (outcome.status, outcome.output, outcome.errors) == (0, 2 * printed, "")
    assert outcome.growth[0] == 0
    assert not cyclic or outcome.cyclic >= 5000, outcome.cyclic
    assert not threshold or not cyclic or outcome.collections > 2, outcome.collections


@on_runtime
def test_a_large_object_is_known_to_the_collector(tmp_path):
    """The runtime maps such an object by itself, so the index of managed addresses has to know it."""
    text = """
    (define kept (make-vector 200000 (list 1 2 3)))
    (define (fill n) (if (= n 0) 'done (let ((v (make-vector 100000 '()))) (vector-set! v 99999 v) (fill (- n 1)))))
    (fill 20)
    (display (vector-ref kept 199999)) (newline)
    """
    command = link_with_runtime(PROGRAMS["scheme"][0](text), tmp_path, runtime_archive())
    outcome = run_on_runtime(command, 5, tmp_path, rounds=2, timeout=60)
    assert (outcome.status, outcome.output, outcome.errors) == (0, "(1 2 3)\n" * 2, "")
    assert outcome.growth[0] == 0 and outcome.cyclic >= 20
