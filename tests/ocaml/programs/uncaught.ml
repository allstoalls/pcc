exception E of int * string * bool
module M = struct exception F end
let () = try raise M.F with e -> print_endline (Printexc.to_string e)
let f x = match x with 1 -> 2
let () = try ignore (f 3) with Match_failure (_, l, c) -> print_int l; print_int c; print_newline ()
let () = raise (E (1, "a", true))
