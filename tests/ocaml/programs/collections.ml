module SM = Map.Make (String)
module IS = Set.Make (Int)
let words = ["the"; "cat"; "sat"; "on"; "the"; "mat"; "the"; "end"]
let m = List.fold_left (fun m w -> SM.update w (function None -> Some 1 | Some n -> Some (n + 1)) m) SM.empty words
let () = SM.iter (fun k v -> Printf.printf "%s=%d " k v) m; print_newline ()
let s = List.fold_left (fun s i -> IS.add (i * 7 mod 31) s) IS.empty (List.init 40 (fun i -> i))
let () = IS.iter (Printf.printf "%d ") (IS.filter (fun x -> x mod 2 = 0) s); Printf.printf "| %d\n" (IS.cardinal s)
let h = Hashtbl.create 16
let () = List.iteri (fun i w -> Hashtbl.add h w i) words; for i = 0 to 60 do Hashtbl.replace h (string_of_int i) i done
let () = Hashtbl.iter (fun k v -> Printf.printf "%s:%d " k v) h; print_newline (); Hashtbl.remove h "the"; print_int (Hashtbl.length h); print_newline ()
let g = Hashtbl.create 1
let () = for i = -20 to 20 do Hashtbl.add g (i * 1000003, i) i done; Hashtbl.iter (fun (_, k) _ -> print_int k; print_char ' ') g; print_newline ()
let q = Queue.create ()
let () = for i = 1 to 5 do Queue.add i q done; ignore (Queue.take q); Queue.iter print_int q; print_newline ()
let b = Buffer.create 1
let () = for i = 1 to 10 do Buffer.add_string b (string_of_int i) done; Buffer.add_char b '!'; print_endline (Buffer.contents b)
let rec ones = 1 :: ones
let () = print_int (List.nth ones 100); print_newline ()
let f (type a) (x : a) (y : a) = x = y
let () = print_string (string_of_bool (f 1 1)); print_newline (); prerr_endline "bye"; exit 3
