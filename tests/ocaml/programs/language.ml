type color = Red | Green of int | Pair of int * int
type point = { mutable x : int; y : string }
type ('a, 'b) t = L of 'a | R of 'b and s = int list
let show = function Red -> "red" | Green n -> "green " ^ string_of_int n | Pair (a, b) -> string_of_int (a - b)
let () = List.iter (fun c -> print_endline (show c)) [Red; Green 3; Pair (5, 7)]
let p = { x = 1; y = "s" }
let h = p.x <- 2; { p with y = "q" }
let () = print_int p.x; print_string h.y; print_int h.x; print_newline ()
let q : int -> int = function 0 | 1 as z -> z | n when n < 0 -> - n | _ -> 3
let () = print_int (q 0 + q 1 + q (-5) + q 8); print_newline ()
let r = ref 0
let () = r := !r + 1; for i = 0 to 3 do print_int i done; while !r > -3 do print_char '.'; decr r done; print_newline ()
let u = [1; 2] @ 3 :: [] and v = [|1;2|].(0)
let () = print_int (List.length u + v); print_newline ()
let () = print_int (compare [1;2;3] [1;2;4]); print_int (compare "b" "a"); print_int (compare (1, "x") (1, "x")); print_newline ()
let a x = print_string x; print_string ";"; 1
let () = ignore (a "1" + a "2"); ignore (a "3", a "4"); ignore [a "5"; a "6"]; ignore (min (a "7") (a "8")); print_newline ()
exception E of int
exception Lost of string * int
let () = try raise (E 4) with E n -> print_int n; print_newline ()
let find p l = try List.find p l with Not_found -> -1
let () = print_int (find (fun x -> x > 2) u); print_int (find (fun x -> x > 5) u); print_newline ()
let () = print_int (try (try raise (E 1) with Lost _ -> 5) with E n -> n + 10); print_newline ()
let () = match List.hd [] with exception Failure m -> print_endline m | n -> print_int n
let () = print_endline (match (1, "b", 'c') with (1, "a", _) -> "no" | (_, "b", 'a'..'d') -> "yes" | _ -> "other")
let () = Printf.printf "%d %s %5d|%-5d|%05d %x %c %b %S %C%%\n" 3 "hey" 42 42 (-42) 255 'z' true "a\"b\n" '\''
let () = print_string (Printf.sprintf "[%3s]%s\n" "a" "b")
module M = struct let a = 1 module N = struct let b = 2 end let f x = x + a end
let () = print_int (M.f M.N.b); print_newline ()
let compose f g x = f (g x)
let () = print_int (compose (( + ) 1) (( * ) 2) 5); print_newline ()
let () = print_endline (String.concat ", " (List.map string_of_int (List.sort compare [3; 1; 2])))
let lz = lazy (print_string "once "; 5)
let () = print_int (Lazy.force lz + Lazy.force lz); print_newline ()
let () = try ignore (1 / 0) with Division_by_zero -> print_endline "div"
let () = try ignore [|1|].(3) with Invalid_argument s -> print_endline s
let ( let* ) o f = match o with Some v -> f v | None -> None
let () = match (let* x = Some 1 in let* y = Some 2 in Some (x + y)) with Some n -> print_int n; print_newline () | None -> ()
let rec even n = n = 0 || odd (n - 1) and odd n = n <> 0 && even (n - 1)
let () = print_string (string_of_bool (even 1000001)); print_newline ()
let () = print_int max_int; print_int min_int; print_newline ()
let () = print_int (max_int + 1); print_int (7 / -2); print_int (-7 mod 3); print_int (-7 asr 1); print_int (-1 lsr 60); print_newline ()
let id x = x
let () = print_int (id 1); print_endline (id "s")
let () = print_string (if 1.5 +. 2. > 3. then "f" else "g"); print_newline ()
