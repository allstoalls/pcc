module type Ord = sig type t val compare : t -> t -> int end
module Tree (O : Ord) = struct
  type t = Leaf | Node of t * O.t * t
  let empty = Leaf
  let rec add x = function
    | Leaf -> Node (Leaf, x, Leaf)
    | Node (l, y, r) as t -> let c = O.compare x y in
      if c = 0 then t else if c < 0 then Node (add x l, y, r) else Node (l, y, add x r)
  let rec iter f = function Leaf -> () | Node (l, x, r) -> iter f l; f x; iter f r
end
module Ints = Tree (struct type t = int let compare a b = compare a b end)
module Strings = Tree (String)
let () = Ints.iter (fun n -> print_int n; print_char ' ') (List.fold_left (fun t x -> Ints.add x t) Ints.empty [5; 2; 8; 2; 1])
let () = Strings.iter print_endline (Strings.add "b" (Strings.add "a" Strings.empty))
type expr = Num of int | Add of expr * expr | Mul of expr * expr | Neg of expr | Var of string
let rec eval env = function
  | Num n -> n | Add (a, b) -> eval env a + eval env b | Mul (Num 0, _) | Mul (_, Num 0) -> 0
  | Mul (a, b) -> eval env a * eval env b | Neg (Neg e) -> eval env e | Neg e -> - (eval env e) | Var s -> List.assoc s env
let () = print_int (eval ["x", 7] (Add (Mul (Num 6, Var "x"), Neg (Neg (Num 1))))); print_newline ()
let queens n =
  let rec safe q d = function [] -> true | c :: cs -> c <> q && c <> q + d && c <> q - d && safe q (d + 1) cs in
  let rec place k qs = if k = 0 then 1 else
    let total = ref 0 in
    for q = 1 to n do if safe q 1 qs then total := !total + place (k - 1) (q :: qs) done; !total in
  place n []
let () = Printf.printf "%d\n" (queens 6)
let sieve n =
  let a = Array.make (n + 1) true in
  let rec go i acc = if i > n then List.rev acc else if a.(i) then begin
      let j = ref (i * i) in while !j <= n do a.(!j) <- false; j := !j + i done; go (i + 1) (i :: acc) end
    else go (i + 1) acc in go 2 []
let () = print_endline (String.concat " " (List.map string_of_int (sieve 50)))
let counter () = let n = ref 0 in fun () -> incr n; !n
let () = let c = counter () in ignore (c ()); ignore (c ()); print_int (c ()); print_newline ()
let rec ack m n = if m = 0 then n + 1 else if n = 0 then ack (m - 1) 1 else ack (m - 1) (ack m (n - 1))
let () = print_int (ack 2 3); print_newline ()
let () = print_int (List.fold_left ( + ) 0 (List.init 1000 (fun i -> i))); print_newline ()
let f ~x ~y = x - y
let () = print_int (f ~y:1 ~x:5); print_newline ()
let () = assert (1 = 1); raise (Failure "end\t\"x\"")
