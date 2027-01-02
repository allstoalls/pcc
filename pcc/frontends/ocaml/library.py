"""The part of the standard library that programs can use, written in OCaml.

It is compiled together with every program, and only what a program reaches
stays in it. Behaviour and evaluation order follow OCaml 5.
"""

SOURCE = r'''
type 'a ref = { mutable contents : 'a }
type 'a option = None | Some of 'a
type ('a, 'b) result = Ok of 'a | Error of 'b

exception Not_found
exception Failure of string
exception Invalid_argument of string
exception Division_by_zero
exception End_of_file
exception Exit
exception Stack_overflow
exception Out_of_memory
exception Sys_error of string
exception Match_failure of string * int * int
exception Assert_failure of string * int * int

external ref : 'a -> 'a ref = "%makemutable"
external ( ! ) : 'a ref -> 'a = "%field0"
external ( := ) : 'a ref -> 'a -> unit = "%setfield0"
external incr : int ref -> unit = "%incr"
external decr : int ref -> unit = "%decr"
external ignore : 'a -> unit = "%ignore"
external not : bool -> bool = "%boolnot"
external ( && ) : bool -> bool -> bool = "%sequand"
external ( || ) : bool -> bool -> bool = "%sequor"
external ( = ) : 'a -> 'a -> bool = "%equal"
external ( <> ) : 'a -> 'a -> bool = "%notequal"
external ( < ) : 'a -> 'a -> bool = "%lessthan"
external ( > ) : 'a -> 'a -> bool = "%greaterthan"
external ( <= ) : 'a -> 'a -> bool = "%lessequal"
external ( >= ) : 'a -> 'a -> bool = "%greaterequal"
external compare : 'a -> 'a -> int = "%compare"
external ( == ) : 'a -> 'a -> bool = "%eq"
external ( != ) : 'a -> 'a -> bool = "%noteq"
external ( ~- ) : int -> int = "%negint"
external ( ~+ ) : int -> int = "%identity"
external succ : int -> int = "%succint"
external pred : int -> int = "%predint"
external ( + ) : int -> int -> int = "%addint"
external ( - ) : int -> int -> int = "%subint"
external ( * ) : int -> int -> int = "%mulint"
external ( / ) : int -> int -> int = "%divint"
external ( mod ) : int -> int -> int = "%modint"
external ( land ) : int -> int -> int = "%andint"
external ( lor ) : int -> int -> int = "%orint"
external ( lxor ) : int -> int -> int = "%xorint"
external ( lsl ) : int -> int -> int = "%lslint"
external ( lsr ) : int -> int -> int = "%lsrint"
external ( asr ) : int -> int -> int = "%asrint"
external ( +. ) : float -> float -> float = "%addfloat"
external ( -. ) : float -> float -> float = "%subfloat"
external ( *. ) : float -> float -> float = "%mulfloat"
external ( /. ) : float -> float -> float = "%divfloat"
external float_of_int : int -> float = "%floatofint"
external sqrt : float -> float = "caml_sqrt_float"
external exp : float -> float = "caml_exp_float"
external expm1 : float -> float = "caml_expm1_float"
external log : float -> float = "caml_log_float"
external log10 : float -> float = "caml_log10_float"
external log1p : float -> float = "caml_log1p_float"
external sin : float -> float = "caml_sin_float"
external cos : float -> float = "caml_cos_float"
external tan : float -> float = "caml_tan_float"
external asin : float -> float = "caml_asin_float"
external acos : float -> float = "caml_acos_float"
external atan : float -> float = "caml_atan_float"
external atan2 : float -> float -> float = "caml_atan2_float"
external sinh : float -> float = "caml_sinh_float"
external cosh : float -> float = "caml_cosh_float"
external tanh : float -> float = "caml_tanh_float"
external floor : float -> float = "caml_floor_float"
external ceil : float -> float = "caml_ceil_float"
external ( ** ) : float -> float -> float = "caml_power_float"
external float : int -> float = "%floatofint"
external fst : 'a * 'b -> 'a = "%field0"
external snd : 'a * 'b -> 'b = "%field1"
external ( |> ) : 'a -> ('a -> 'b) -> 'b = "%revapply"
external ( @@ ) : ('a -> 'b) -> 'a -> 'b = "%apply"
external raise : exn -> 'a = "%raise"
external raise_notrace : exn -> 'a = "%raise"
external int_of_char : char -> int = "%identity"
external unsafe_char : int -> char = "%identity"

external text_size : string -> int = "%string_length"
external text_at : string -> int -> char = "%string_unsafe_get"
external new_bytes : int -> bytes = "%pcc_new_bytes"
external put : bytes -> int -> char -> unit = "%bytes_unsafe_set"
external freeze : bytes -> string = "%identity"
external blit_text : string -> int -> bytes -> int -> int -> unit = "%pcc_blit"
external fill_bytes : bytes -> int -> int -> char -> unit = "%pcc_fill"
external buffer_capacity : int -> int -> int = "%pcc_capacity"
external concat_text : string -> string -> string = "%pcc_concat"
external find_text : string -> string -> int -> int = "%pcc_find"
external fill_fields : 'a array -> int -> int -> 'a -> unit = "%pcc_fill_fields"
external copy_fields : 'a array -> int -> 'a array -> int -> int -> unit = "%pcc_copy_fields"
external write : string -> unit = "%pcc_write"
external write_error : string -> unit = "%pcc_write_error"
external exit : int -> 'a = "%pcc_exit"
external magic : 'a -> 'b = "%identity"
external is_int : 'a -> bool = "%pcc_is_int"
external is_text : 'a -> bool = "%pcc_is_text"
external is_float : 'a -> bool = "%pcc_is_float"
external is_array : 'a -> bool = "%pcc_is_array"
external is_function : 'a -> bool = "%pcc_is_function"
external tag_of : 'a -> int = "%pcc_tag"
external size_of : 'a -> int = "%pcc_size"
external field_of : 'a -> int -> 'b = "%pcc_field"
external float_equal : float -> float -> bool = "%pcc_float_equal"
external float_less : float -> float -> bool = "%pcc_float_less"

let max_int = 4611686018427387903
let min_int = -4611686018427387904
let lnot n = n lxor (-1)
let abs n = if n >= 0 then n else - n
let min a b = if a <= b then a else b
let max a b = if a >= b then a else b

let ( ^ ) a b = concat_text a b

let string_of_int n =
  let rec width n count = if n > -10 then count else width (n / 10) (count + 1) in
  let low = if n < 0 then n else - n in
  let digits = width low 1 in
  let size = if n < 0 then digits + 1 else digits in
  let result = new_bytes size in
  let rec fill n at =
    put result at (unsafe_char (48 - n mod 10));
    if n <= -10 then fill (n / 10) (at - 1) in
  fill low (size - 1);
  if n < 0 then put result 0 '-';
  freeze result

let string_of_bool b = if b then "true" else "false"

external string_compare : string -> string -> int = "caml_string_compare"
let string_equal a b = text_size a = text_size b && string_compare a b = 0

let escaped quote s =
  let n = text_size s in
  let rec go i result =
    if i = n then result
    else
      let c = text_at s i in
      let code = int_of_char c in
      let piece =
        if c = '\n' then "\\n" else if c = '\t' then "\\t" else if c = '\r' then "\\r"
        else if c = '\b' then "\\b" else if c = '\\' then "\\\\" else if c = quote then
          (let b = new_bytes 2 in put b 0 '\\'; put b 1 c; freeze b)
        else if code >= 32 && code < 127 then (let b = new_bytes 1 in put b 0 c; freeze b)
        else
          (let b = new_bytes 4 in
           put b 0 '\\'; put b 1 (unsafe_char (48 + code / 100));
           put b 2 (unsafe_char (48 + code / 10 mod 10)); put b 3 (unsafe_char (48 + code mod 10)); freeze b) in
      go (i + 1) (result ^ piece) in
  go 0 ""

(* The name and the simple arguments of an exception. *)
let exception_fields quote (e : exn) =
  let count = size_of e - 1 in
  let show i =
    let value = field_of e (i + 1) in
    if is_int value then string_of_int (magic value)
    else if is_text value then "\"" ^ (if quote then escaped '"' (magic value) else magic value) ^ "\""
    else "_" in
  let rec rest i = if i = count then ")" else ", " ^ show i ^ rest (i + 1) in
  let name : string = field_of e 0 in
  let arguments = if count = 0 then "" else "(" ^ show 0 ^ rest 1 in
  name ^ arguments

(* The text of an exception, as Printexc writes it. *)
let exception_text e =
  let place file line first last what =
    "File \"" ^ file ^ "\", line " ^ string_of_int line ^ ", characters " ^ string_of_int first ^ "-"
    ^ string_of_int last ^ ": " ^ what in
  match e with
  | Match_failure (file, line, column) -> place file line column (column + 5) "Pattern matching failed"
  | Assert_failure (file, line, column) -> place file line column (column + 6) "Assertion failed"
  | Stack_overflow -> "Stack overflow"
  | Out_of_memory -> "Out of memory"
  | _ -> exception_fields true e

let uncaught e = write_error ("Fatal error: exception " ^ exception_text e ^ "\n")
let uncaught_plainly e = write_error ("Fatal error: exception " ^ exception_fields false e ^ "\n")

let failwith s = raise (Failure s)
let invalid_arg s = raise (Invalid_argument s)

(* Structural order on every value. Floats: nan equals itself and is below all others. *)
let rec structural_compare a b =
  if is_int a then
    (if is_int b then
       (let x : int = magic a and y : int = magic b in if x < y then -1 else if x > y then 1 else 0)
     else -1)
  else if is_int b then 1
  else if is_text a then string_compare (magic a) (magic b)
  else if is_float a then
    (let x : float = magic a and y : float = magic b in
     if float_less x y then -1 else if float_less y x then 1 else if float_equal x y then 0
     else if float_equal y y then -1 else if float_equal x x then 1 else 0)
  else if is_function a || is_function b then invalid_arg "compare: functional value"
  else
    let n = if is_array a then text_size (magic a) else size_of a
    and m = if is_array b then text_size (magic b) else size_of b in
    let rec fields i =
      if i = n then 0
      else
        let c = structural_compare (field_of a i) (field_of b i) in
        if c <> 0 then c else fields (i + 1) in
    if n < m then -1 else if n > m then 1
    else if is_array a then fields 0
    else
      let s = tag_of a and t = tag_of b in
      if s < t then -1 else if s > t then 1 else fields 0

let rec structural_equal a b =
  if is_int a then is_int b && (magic a : int) = magic b
  else if is_int b then false
  else if is_text a then string_equal (magic a) (magic b)
  else if is_float a then float_equal (magic a) (magic b)
  else if is_function a || is_function b then invalid_arg "compare: functional value"
  else
    let n = if is_array a then text_size (magic a) else size_of a
    and m = if is_array b then text_size (magic b) else size_of b in
    let rec fields i = i = n || structural_equal (field_of a i) (field_of b i) && fields (i + 1) in
    n = m && (is_array a || tag_of a = tag_of b) && fields 0

(* The order operators differ from compare on nan only: every comparison with it is false. *)
let rec unordered a b =
  if is_int a || is_int b || is_text a then false
  else if is_float a then not (float_equal (magic a) (magic a) && float_equal (magic b) (magic b))
  else false
let structural_less a b = not (unordered a b) && structural_compare a b < 0
let structural_less_equal a b = not (unordered a b) && structural_compare a b <= 0

let print_string s = write s
let print_int n = write (string_of_int n)
let print_char c = let b = new_bytes 1 in put b 0 c; write (freeze b)
let print_newline () = write "\n"
let print_endline s = write (s ^ "\n")
let prerr_string s = write_error s
let prerr_endline s = write_error (s ^ "\n")
type out_channel = Stdout | Stderr
let stdout = Stdout
let stderr = Stderr
let output_string channel s = match channel with Stdout -> write s | Stderr -> write_error s
let output_char channel c = output_string channel (let b = new_bytes 1 in put b 0 c; freeze b)
let flush (_ : out_channel) = ()
let prerr_int n = write_error (string_of_int n)
let prerr_newline () = write_error "\n"
let char_of_int n = if n < 0 || n > 255 then invalid_arg "char_of_int" else unsafe_char n

(* `width` pads on the left, or on the right when `left`; zeros go after the sign. *)
let pad width left zero s =
  let n = text_size s in
  if n >= width then s
  else
    let b = new_bytes width in
    for i = 0 to width - 1 do put b i (if zero && not left then '0' else ' ') done;
    if left then blit_text s 0 b 0 n
    else if zero && n > 0 && (text_at s 0 = '-' || text_at s 0 = '+') then
      (put b 0 (text_at s 0); blit_text s 1 b (width - n + 1) (n - 1))
    else blit_text s 0 b (width - n) n;
    freeze b

(* The digits of a word without its sign, in base 8 or 16. *)
let digits shift upper n =
  let rec size n count = if n = 0 then count else size (n lsr shift) (count + 1) in
  let count = max 1 (size n 0) in
  let b = new_bytes count in
  let rec fill n at =
    if at >= 0 then begin
      let d = n land (1 lsl shift - 1) in
      put b at (unsafe_char (if d < 10 then 48 + d else if upper then 55 + d else 87 + d));
      fill (n lsr shift) (at - 1)
    end in
  fill n (count - 1); freeze b

let char_text c = let b = new_bytes 1 in put b 0 c; freeze b
let quoted_text s = "\"" ^ escaped '"' s ^ "\""
let quoted_char c = "'" ^ escaped '\'' (char_text c) ^ "'"

external format_run : ('a, 'r) format -> (string -> 'r) -> 'a = "%pcc_format"

module Printf = struct
  let printf f = format_run f print_string
  let eprintf f = format_run f prerr_string
  let sprintf f = format_run f (fun s -> s)
  let ksprintf k f = format_run f k
  let fprintf channel f = format_run f (output_string channel)
end

module Printexc = struct
  let to_string = exception_text
end

let rec ( @ ) a b = match a with [] -> b | x :: rest -> x :: (rest @ b)

module Fun = struct
  external id : 'a -> 'a = "%identity"
  let const c _ = c
  let flip f x y = f y x
  let negate p v = not (p v)
end

module Lazy = struct
  external force : 'a lazy_t -> 'a = "%lazy_force"
end

module Option = struct
  let none = None
  let some v = Some v
  let value o ~default = match o with Some v -> v | None -> default
  let get = function Some v -> v | None -> invalid_arg "option is None"
  let bind o f = match o with Some v -> f v | None -> None
  let map f = function Some v -> Some (f v) | None -> None
  let iter f = function Some v -> f v | None -> ()
  let is_none = function None -> true | Some _ -> false
  let is_some = function None -> false | Some _ -> true
  let to_list = function None -> [] | Some v -> [v]
end

module List = struct
  let rec length_from n = function [] -> n | _ :: rest -> length_from (n + 1) rest
  let length l = length_from 0 l
  let cons x l = x :: l
  let hd = function [] -> failwith "hd" | x :: _ -> x
  let tl = function [] -> failwith "tl" | _ :: rest -> rest
  let nth l n =
    if n < 0 then invalid_arg "List.nth" else
    let rec go l n = match l with [] -> failwith "nth" | x :: rest -> if n = 0 then x else go rest (n - 1) in
    go l n
  let rec rev_append a b = match a with [] -> b | x :: rest -> rev_append rest (x :: b)
  let rev l = rev_append l []
  let append = ( @ )
  let rec init_from i n f = if i >= n then [] else let x = f i in x :: init_from (i + 1) n f
  let init n f = if n < 0 then invalid_arg "List.init" else init_from 0 n f
  let rec concat = function [] -> [] | l :: rest -> l @ concat rest
  let flatten = concat
  let rec map f = function [] -> [] | x :: rest -> let y = f x in y :: map f rest
  let rec mapi_from i f = function [] -> [] | x :: rest -> let y = f i x in y :: mapi_from (i + 1) f rest
  let mapi f l = mapi_from 0 f l
  let rev_map f l =
    let rec go acc = function [] -> acc | x :: rest -> go (f x :: acc) rest in go [] l
  let rec iter f = function [] -> () | x :: rest -> f x; iter f rest
  let rec iteri_from i f = function [] -> () | x :: rest -> f i x; iteri_from (i + 1) f rest
  let iteri f l = iteri_from 0 f l
  let rec fold_left f acc = function [] -> acc | x :: rest -> fold_left f (f acc x) rest
  let rec fold_right f l acc = match l with [] -> acc | x :: rest -> f x (fold_right f rest acc)
  let rec map2 f a b = match a, b with
    | [], [] -> [] | x :: a, y :: b -> let z = f x y in z :: map2 f a b
    | _ -> invalid_arg "List.map2"
  let rec iter2 f a b = match a, b with
    | [], [] -> () | x :: a, y :: b -> f x y; iter2 f a b | _ -> invalid_arg "List.iter2"
  let rec fold_left2 f acc a b = match a, b with
    | [], [] -> acc | x :: a, y :: b -> fold_left2 f (f acc x y) a b | _ -> invalid_arg "List.fold_left2"
  let rec for_all p = function [] -> true | x :: rest -> p x && for_all p rest
  let rec exists p = function [] -> false | x :: rest -> p x || exists p rest
  let rec mem x = function [] -> false | y :: rest -> compare y x = 0 || mem x rest
  let rec memq x = function [] -> false | y :: rest -> y == x || memq x rest
  let rec assoc x = function [] -> raise Not_found | (k, v) :: rest -> if compare k x = 0 then v else assoc x rest
  let rec assoc_opt x = function [] -> None | (k, v) :: rest -> if compare k x = 0 then Some v else assoc_opt x rest
  let rec mem_assoc x = function [] -> false | (k, _) :: rest -> compare k x = 0 || mem_assoc x rest
  let rec remove_assoc x = function
    | [] -> [] | (k, _ as pair) :: rest -> if compare k x = 0 then rest else pair :: remove_assoc x rest
  let rec find p = function [] -> raise Not_found | x :: rest -> if p x then x else find p rest
  let rec find_opt p = function [] -> None | x :: rest -> if p x then Some x else find_opt p rest
  let rec find_map f = function
    | [] -> None | x :: rest -> (match f x with Some _ as found -> found | None -> find_map f rest)
  let rec filter p = function [] -> [] | x :: rest -> if p x then x :: filter p rest else filter p rest
  let find_all = filter
  let rec filter_map f = function
    | [] -> [] | x :: rest -> (match f x with None -> filter_map f rest | Some v -> v :: filter_map f rest)
  let concat_map f l = concat (map f l)
  let partition p l =
    let rec go yes no = function
      | [] -> (rev yes, rev no) | x :: rest -> if p x then go (x :: yes) no rest else go yes (x :: no) rest in
    go [] [] l
  let rec split = function [] -> ([], []) | (a, b) :: rest -> let (x, y) = split rest in (a :: x, b :: y)
  let rec combine a b = match a, b with
    | [], [] -> [] | x :: a, y :: b -> (x, y) :: combine a b | _ -> invalid_arg "List.combine"
  let rec merge cmp a b = match a, b with
    | [], l | l, [] -> l
    | x :: s, y :: t -> if cmp x y <= 0 then x :: merge cmp s b else y :: merge cmp a t
  let stable_sort cmp l =
    let rec sort n l = match n, l with
      | 1, x :: rest -> ([x], rest)
      | _ -> let half = n / 2 in
        let (a, rest) = sort half l in
        let (b, rest) = sort (n - half) rest in
        (merge cmp a b, rest) in
    match l with [] -> [] | _ -> fst (sort (length l) l)
  let sort = stable_sort
  let fast_sort = stable_sort
  let sort_uniq cmp l =
    let rec go = function
      | x :: (y :: _ as rest) -> if cmp x y = 0 then go rest else x :: go rest | l -> l in
    go (stable_sort cmp l)
  let rec compare cmp a b = match a, b with
    | [], [] -> 0 | [], _ -> -1 | _, [] -> 1
    | x :: a, y :: b -> let c = cmp x y in if c <> 0 then c else compare cmp a b
  let rec equal eq a b = match a, b with
    | [], [] -> true | x :: a, y :: b -> eq x y && equal eq a b | _ -> false
end

module Char = struct
  type t = char
  external code : char -> int = "%identity"
  let chr n = if n < 0 || n > 255 then invalid_arg "Char.chr" else unsafe_char n
  let lowercase_ascii c = if c >= 'A' && c <= 'Z' then unsafe_char (code c + 32) else c
  let uppercase_ascii c = if c >= 'a' && c <= 'z' then unsafe_char (code c - 32) else c
  let compare (a : char) b = compare a b
  let equal (a : char) b = a = b
end

let split_text sep s piece =
  let delim = new_bytes 1 in put delim 0 sep;
  let rec go at acc =
    let next = find_text s (freeze delim) at in
    if next < 0 then List.rev (piece at (text_size s - at) :: acc)
    else go (next + 1) (piece at (next - at) :: acc) in
  go 0 []

module Bytes = struct
  type t = bytes
  external length : bytes -> int = "%bytes_length"
  external get : bytes -> int -> char = "%bytes_safe_get"
  external set : bytes -> int -> char -> unit = "%bytes_safe_set"
  let make n c =
    if n < 0 then invalid_arg "Bytes.create" else
    let b = new_bytes n in
    fill_bytes b 0 n c; b
  let create n = make n '\000'
  let sub (b : bytes) at n =
    if at < 0 || n < 0 || at > length b - n then invalid_arg "String.sub / Bytes.sub" else
    let r = new_bytes n in blit_text (freeze b) at r 0 n; r
  let copy b = sub b 0 (length b)
  external cat : bytes -> bytes -> bytes = "%pcc_concat"
  let split_on_char sep b = split_text sep (freeze b) (sub b)
  let sub_string b at n = freeze (sub b at n)
  let fill b at n c =
    if at < 0 || n < 0 || at > length b - n then invalid_arg "Bytes.fill" else
    fill_bytes b at n c
  let blit_string s start b at n =
    if start < 0 || at < 0 || n < 0 || start > text_size s - n || at > length b - n
    then invalid_arg "String.blit / Bytes.blit_string" else blit_text s start b at n
  let blit src start dst at n =
    if start < 0 || at < 0 || n < 0 || start > length src - n || at > length dst - n
    then invalid_arg "Bytes.blit" else blit_text (freeze src) start dst at n
  let to_string b = sub_string b 0 (length b)
  let of_string s = let n = text_size s in let b = new_bytes n in blit_text s 0 b 0 n; b
end

module String = struct
  type t = string
  let blit = Bytes.blit_string
  external length : string -> int = "%string_length"
  external get : string -> int -> char = "%string_safe_get"
  let make n c = freeze (Bytes.make n c)
  let init n f =
    if n < 0 then invalid_arg "Bytes.create" else
    let b = new_bytes n in
    for i = 0 to n - 1 do put b i (f i) done; freeze b
  let sub s at n =
    if at < 0 || n < 0 || at > text_size s - n then invalid_arg "String.sub / Bytes.sub" else
    let b = new_bytes n in blit_text s at b 0 n; freeze b
  let concat sep l =
    let rec size n first = function
      | [] -> n | s :: rest -> size (n + text_size s + (if first then 0 else text_size sep)) false rest in
    let b = new_bytes (size 0 true l) in
    let rec fill at first = function
      | [] -> ()
      | s :: rest ->
        let at = if first then at else (blit_text sep 0 b at (text_size sep); at + text_size sep) in
        blit_text s 0 b at (text_size s); fill (at + text_size s) false rest in
    fill 0 true l; freeze b
  let iter f s = for i = 0 to text_size s - 1 do f (text_at s i) done
  let iteri f s = for i = 0 to text_size s - 1 do f i (text_at s i) done
  let map f s = init (text_size s) (fun i -> f (text_at s i))
  let lowercase_ascii s = map Char.lowercase_ascii s
  let uppercase_ascii s = map Char.uppercase_ascii s
  let rec index_rec s n i c = if i >= n then raise Not_found else if text_at s i = c then i else index_rec s n (i + 1) c
  let index s c = index_rec s (text_size s) 0 c
  let contains s c =
    let n = text_size s in let rec go i = i < n && (text_at s i = c || go (i + 1)) in go 0
  let split_on_char sep s = split_text sep s (sub s)
  let equal a b = string_equal a b
  let compare a b = string_compare a b
  let escaped s = escaped '"' s
end

module Array = struct
  external length : 'a array -> int = "%array_length"
  external get : 'a array -> int -> 'a = "%array_safe_get"
  external set : 'a array -> int -> 'a -> unit = "%array_safe_set"
  external unsafe_get : 'a array -> int -> 'a = "%array_unsafe_get"
  external unsafe_set : 'a array -> int -> 'a -> unit = "%array_unsafe_set"
  external make : int -> 'a -> 'a array = "caml_make_vect"
  let init n f =
    if n = 0 then [||] else if n < 0 then invalid_arg "Array.init" else
    let a = make n (f 0) in
    for i = 1 to n - 1 do unsafe_set a i (f i) done; a
  let make_matrix n m v = init n (fun _ -> make m v)
  let copy a = init (length a) (fun i -> unsafe_get a i)
  let append a b =
    let n = length a in init (n + length b) (fun i -> if i < n then unsafe_get a i else unsafe_get b (i - n))
  let sub a at n =
    if at < 0 || n < 0 || at > length a - n then invalid_arg "Array.sub" else init n (fun i -> unsafe_get a (at + i))
  let fill a at n v =
    if at < 0 || n < 0 || at > length a - n then invalid_arg "Array.fill" else
    fill_fields a at n v
  let blit a i b j n =
    if n < 0 || i < 0 || i > length a - n || j < 0 || j > length b - n then invalid_arg "Array.blit" else
    copy_fields b j a i n
  let iter f a = for i = 0 to length a - 1 do f (unsafe_get a i) done
  let iteri f a = for i = 0 to length a - 1 do f i (unsafe_get a i) done
  let map f a = init (length a) (fun i -> f (unsafe_get a i))
  let mapi f a = init (length a) (fun i -> f i (unsafe_get a i))
  let fold_left f x a =
    let rec go i x = if i = length a then x else go (i + 1) (f x (unsafe_get a i)) in go 0 x
  let fold_right f a x =
    let rec go i x = if i < 0 then x else go (i - 1) (f (unsafe_get a i) x) in go (length a - 1) x
  let to_list a = fold_right (fun x l -> x :: l) a []
  let of_list = function
    | [] -> [||]
    | x :: _ as l -> let a = make (List.length l) x in List.iteri (fun i x -> unsafe_set a i x) l; a
  let exists p a = let n = length a in let rec go i = i < n && (p (unsafe_get a i) || go (i + 1)) in go 0
  let for_all p a = let n = length a in let rec go i = i = n || p (unsafe_get a i) && go (i + 1) in go 0
  let stable_sort cmp a = List.iteri (fun i x -> unsafe_set a i x) (List.stable_sort cmp (to_list a))
  let sort = stable_sort
end

module Int = struct
  type t = int
  let compare (a : int) b = compare a b
  let equal (a : int) b = a = b
  let to_string = string_of_int
  let abs = abs
  let min (a : int) b = if a <= b then a else b
  let max (a : int) b = if a >= b then a else b
end

module Sys = struct
  let word_size = 64
  let int_size = 63
  let big_endian = false
  let max_string_length = 144115188075855863
  let max_array_length = 18014398509481983
  external opaque_identity : 'a -> 'a = "%opaque"
end

(* Memory needs no request here, so these calls have nothing to do. *)
module Gc = struct
  let minor () = ()
  let major () = ()
  let full_major () = ()
  let compact () = ()
end

module Stack = struct
  type 'a t = { mutable items : 'a list; mutable count : int }
  exception Empty
  let create () = { items = []; count = 0 }
  let push x s = s.items <- x :: s.items; s.count <- s.count + 1
  let pop s = match s.items with
    | [] -> raise Empty | x :: rest -> s.items <- rest; s.count <- s.count - 1; x
  let top s = match s.items with [] -> raise Empty | x :: _ -> x
  let pop_opt s = match s.items with [] -> None | _ -> Some (pop s)
  let top_opt s = match s.items with [] -> None | x :: _ -> Some x
  let is_empty s = s.count = 0
  let length s = s.count
  let clear s = s.items <- []; s.count <- 0
  let copy s = { items = s.items; count = s.count }
  let iter f s = List.iter f s.items
  let fold f acc s = List.fold_left f acc s.items
end

module Queue = struct
  (* `back` holds the newest first. *)
  type 'a t = { mutable front : 'a list; mutable back : 'a list; mutable count : int }
  exception Empty
  let create () = { front = []; back = []; count = 0 }
  let add x q = q.back <- x :: q.back; q.count <- q.count + 1
  let push = add
  let settle q = match q.front with [] -> q.front <- List.rev q.back; q.back <- [] | _ -> ()
  let peek q = settle q; match q.front with [] -> raise Empty | x :: _ -> x
  let top = peek
  let take q = settle q; match q.front with
    | [] -> raise Empty | x :: rest -> q.front <- rest; q.count <- q.count - 1; x
  let pop = take
  let take_opt q = if q.count = 0 then None else Some (take q)
  let peek_opt q = if q.count = 0 then None else Some (peek q)
  let is_empty q = q.count = 0
  let length q = q.count
  let clear q = q.front <- []; q.back <- []; q.count <- 0
  let copy q = { front = q.front; back = q.back; count = q.count }
  let iter f q = List.iter f q.front; List.iter f (List.rev q.back)
  let fold f acc q = List.fold_left f (List.fold_left f acc q.front) (List.rev q.back)
  let transfer a b = iter (fun x -> add x b) a; clear a
end

module Buffer = struct
  type t = { mutable data : bytes; mutable size : int; initial : bytes }
  let create n = let initial = new_bytes (max 1 n) in { data = initial; size = 0; initial = initial }
  let reserve b n =
    let have = Bytes.length b.data in
    if n > max_int - b.size then failwith "Buffer.add: cannot grow buffer" else
    if n > have - b.size then begin
      let data = new_bytes (buffer_capacity have (b.size + n)) in
      blit_text (freeze b.data) 0 data 0 b.size; b.data <- data
    end
  let add_char b c = reserve b 1; put b.data b.size c; b.size <- b.size + 1
  let add_substring b s at n =
    if n < 0 || at < 0 || at > text_size s - n then invalid_arg "Buffer.add_substring" else
    (reserve b n; blit_text s at b.data b.size n; b.size <- b.size + n)
  let add_subbytes b data at n = add_substring b (freeze data) at n
  let add_string b s = add_substring b s 0 (text_size s)
  let add_bytes b data = add_string b (freeze data)
  let sub b at n =
    if n < 0 || at < 0 || at > b.size - n then invalid_arg "Buffer.sub"
    else Bytes.sub_string b.data at n
  let truncate b n =
    if n < 0 || n > b.size then invalid_arg "Buffer.truncate" else b.size <- n
  let contents b = Bytes.sub_string b.data 0 b.size
  let add_buffer b other = add_subbytes b other.data 0 other.size
  let length b = b.size
  let clear b = b.size <- 0
  let reset b = b.size <- 0; b.data <- b.initial
end

(* A balanced tree of bindings, for Map and Set. *)
type ('k, 'v) tree = Leaf | Branch of ('k, 'v) tree * 'k * 'v * ('k, 'v) tree * int

module Tree = struct
  let height = function Leaf -> 0 | Branch (_, _, _, _, h) -> h
  let make l k v r =
    let a = height l and b = height r in Branch (l, k, v, r, if a >= b then a + 1 else b + 1)
  let balance l k v r =
    let a = height l and b = height r in
    if a > b + 2 then match l with
      | Branch (ll, lk, lv, lr, _) when height ll >= height lr -> make ll lk lv (make lr k v r)
      | Branch (ll, lk, lv, Branch (a, ck, cv, b, _), _) -> make (make ll lk lv a) ck cv (make b k v r)
      | _ -> make l k v r
    else if b > a + 2 then match r with
      | Branch (rl, rk, rv, rr, _) when height rr >= height rl -> make (make l k v rl) rk rv rr
      | Branch (Branch (a, ck, cv, b, _), rk, rv, rr, _) -> make (make l k v a) ck cv (make b rk rv rr)
      | _ -> make l k v r
    else make l k v r
  let rec add cmp key value = function
    | Leaf -> Branch (Leaf, key, value, Leaf, 1)
    | Branch (l, k, v, r, h) ->
      let c = cmp key k in
      if c = 0 then Branch (l, key, value, r, h)
      else if c < 0 then balance (add cmp key value l) k v r
      else balance l k v (add cmp key value r)
  let rec find cmp key = function
    | Leaf -> None
    | Branch (l, k, v, r, _) ->
      let c = cmp key k in if c = 0 then Some (k, v) else find cmp key (if c < 0 then l else r)
  let rec least = function
    | Leaf -> None | Branch (Leaf, k, v, _, _) -> Some (k, v) | Branch (l, _, _, _, _) -> least l
  let rec greatest = function
    | Leaf -> None | Branch (_, k, v, Leaf, _) -> Some (k, v) | Branch (_, _, _, r, _) -> greatest r
  let rec remove_least = function
    | Leaf -> Leaf | Branch (Leaf, _, _, r, _) -> r
    | Branch (l, k, v, r, _) -> balance (remove_least l) k v r
  let merge a b = match least b with None -> a | Some (k, v) -> balance a k v (remove_least b)
  let rec remove cmp key = function
    | Leaf -> Leaf
    | Branch (l, k, v, r, _) ->
      let c = cmp key k in
      if c = 0 then merge l r
      else if c < 0 then balance (remove cmp key l) k v r else balance l k v (remove cmp key r)
  let rec iter f = function Leaf -> () | Branch (l, k, v, r, _) -> iter f l; f k v; iter f r
  let rec fold f t acc = match t with Leaf -> acc | Branch (l, k, v, r, _) -> fold f r (f k v (fold f l acc))
  let rec map f = function
    | Leaf -> Leaf
    | Branch (l, k, v, r, h) -> let l = map f l in let v = f k v in Branch (l, k, v, map f r, h)
  let size t = fold (fun _ _ n -> n + 1) t 0
  let bindings t = let rec go t acc = match t with
      | Leaf -> acc | Branch (l, k, v, r, _) -> go l ((k, v) :: go r acc) in go t []
end

module Map = struct
  module type OrderedType = sig type t val compare : t -> t -> int end
  module Make (Ord : OrderedType) = struct
    type key = Ord.t
    type 'a t = (Ord.t, 'a) tree
    let cmp = Ord.compare
    let empty = Leaf
    let is_empty = function Leaf -> true | _ -> false
    let singleton k v = Tree.add cmp k v Leaf
    let add k v m = Tree.add cmp k v m
    let find_opt k m = match Tree.find cmp k m with Some (_, v) -> Some v | None -> None
    let find k m = match Tree.find cmp k m with Some (_, v) -> v | None -> raise Not_found
    let mem k m = match Tree.find cmp k m with Some _ -> true | None -> false
    let remove k m = Tree.remove cmp k m
    let update k f m = match f (find_opt k m) with Some v -> add k v m | None -> remove k m
    let iter = Tree.iter
    let fold = Tree.fold
    let map f m = Tree.map (fun _ v -> f v) m
    let mapi = Tree.map
    let cardinal = Tree.size
    let bindings = Tree.bindings
    let min_binding_opt = Tree.least
    let max_binding_opt = Tree.greatest
    let min_binding m = match Tree.least m with Some b -> b | None -> raise Not_found
    let max_binding m = match Tree.greatest m with Some b -> b | None -> raise Not_found
    let choose = min_binding
    let filter p m = Tree.fold (fun k v acc -> if p k v then add k v acc else acc) m Leaf
    let for_all p m = Tree.fold (fun k v acc -> acc && p k v) m true
    let exists p m = Tree.fold (fun k v acc -> acc || p k v) m false
    let union f a b = Tree.fold (fun k v acc -> match find_opt k acc with
        | None -> add k v acc
        | Some w -> (match f k w v with Some v -> add k v acc | None -> remove k acc)) b a
    let compare c a b = List.compare (fun (k, v) (l, w) ->
        let o = cmp k l in if o <> 0 then o else c v w) (bindings a) (bindings b)
    let equal eq a b = List.equal (fun (k, v) (l, w) -> cmp k l = 0 && eq v w) (bindings a) (bindings b)
  end
end

module Set = struct
  module type OrderedType = sig type t val compare : t -> t -> int end
  module Make (Ord : OrderedType) = struct
    type elt = Ord.t
    type t = (Ord.t, unit) tree
    let cmp = Ord.compare
    let empty : t = Leaf
    let is_empty : t -> bool = function Leaf -> true | _ -> false
    let mem x (s : t) = match Tree.find cmp x s with Some _ -> true | None -> false
    let add x (s : t) : t = if mem x s then s else Tree.add cmp x () s
    let singleton x = add x empty
    let remove x (s : t) : t = Tree.remove cmp x s
    let iter f (s : t) = Tree.iter (fun x () -> f x) s
    let fold f (s : t) acc = Tree.fold (fun x () acc -> f x acc) s acc
    let union a b = fold add b a
    let filter p s = fold (fun x acc -> if p x then add x acc else acc) s empty
    let inter a b = filter (fun x -> mem x b) a
    let diff a b = filter (fun x -> not (mem x b)) a
    let partition p s = (filter p s, filter (fun x -> not (p x)) s)
    let for_all p s = fold (fun x acc -> acc && p x) s true
    let exists p s = fold (fun x acc -> acc || p x) s false
    let subset a b = for_all (fun x -> mem x b) a
    let cardinal (s : t) = Tree.size s
    let elements (s : t) = List.map fst (Tree.bindings s)
    let to_list = elements
    let of_list l = List.fold_left (fun s x -> add x s) empty l
    let map f s = fold (fun x acc -> add (f x) acc) s empty
    let key = function Some (x, ()) -> x | None -> raise Not_found
    let min_elt (s : t) = key (Tree.least s)
    let max_elt (s : t) = key (Tree.greatest s)
    let min_elt_opt (s : t) = Option.map fst (Tree.least s)
    let max_elt_opt (s : t) = Option.map fst (Tree.greatest s)
    let choose = min_elt
    let find x (s : t) = key (Tree.find cmp x s)
    let compare a b = List.compare cmp (elements a) (elements b)
    let equal a b = compare a b = 0
  end
end

(* The hash of OCaml's runtime, so tables are visited in the same order. *)
module Hashtbl = struct
  let mask n = n land 0xFFFFFFFF
  let rotate n k = mask (n lsl k) lor (n lsr (32 - k))
  let mix h d =
    let d = mask (rotate (mask (d * 0xcc9e2d51)) 15 * 0x1b873593) in
    mask (rotate (h lxor d) 13 * 5 + 0xe6546b64)
  let finish h =
    let h = mask ((h lxor (h lsr 16)) * 0x85ebca6b) in
    let h = mask ((h lxor (h lsr 13)) * 0xc2b2ae35) in
    (h lxor (h lsr 16)) land 0x3FFFFFFF
  (* An integer is hashed as the machine word 2n + 1. *)
  let mix_int h n =
    let word = mask (2 * n + 1) and high = mask (n asr 31) in
    let sign = if n < 0 then 0xFFFFFFFF else 0 in
    mix h (high lxor sign lxor word)
  let mix_string h s =
    let n = text_size s in
    let used = if n > 256 then 256 else n in
    let byte i = int_of_char (text_at s i) in
    let rec go i h =
      if i + 4 <= used then
        go (i + 4) (mix h (byte i lor (byte (i + 1) lsl 8) lor (byte (i + 2) lsl 16) lor (byte (i + 3) lsl 24)))
      else (i, h) in
    let (i, h) = go 0 h in
    let rest = used - i in
    let h = if rest = 0 then h else
        mix h (byte i lor (if rest > 1 then byte (i + 1) lsl 8 else 0) lor (if rest > 2 then byte (i + 2) lsl 16 else 0)) in
    h lxor n
  let hash_param meaningful total x =
    let queue = Queue.create () in
    let left = ref meaningful and seen = ref 1 and h = ref 0 in
    Queue.add (magic x) queue;
    while !left > 0 && not (Queue.is_empty queue) do
      let v = Queue.take queue in
      if is_int v then (h := mix_int !h (magic v); decr left)
      else if is_text v then (h := mix_string !h (magic v); decr left)
      else if is_float v || is_function v then invalid_arg "Hashtbl.hash: this value is not supported"
      else begin
        let size = if is_array v then text_size (magic v) else size_of v in
        h := mix !h (size lsl 10 lor (if is_array v then 0 else tag_of v)); decr left;
        for i = 0 to size - 1 do
          if !seen < total then (Queue.add (field_of v i) queue; incr seen) done
      end
    done;
    finish !h
  let hash x = hash_param 10 100 x

  type ('a, 'b) t = { mutable size : int; mutable data : ('a * 'b) list array; initial : int }
  let rec power x n = if x >= n then x else power (x * 2) n
  let create n = let n = power 16 n in { size = 0; data = Array.make n []; initial = n }
  let slot h key = hash key land (Array.length h.data - 1)
  let length h = h.size
  let clear h = h.size <- 0; Array.fill h.data 0 (Array.length h.data) []
  let reset h = h.size <- 0; h.data <- Array.make h.initial []
  let copy h = { size = h.size; data = Array.copy h.data; initial = h.initial }
  let grow h =
    let old = h.data in
    let n = Array.length old in
    h.data <- Array.make (2 * n) [];
    for i = 0 to n - 1 do
      List.iter (fun ((k, _) as pair) -> let j = slot h k in h.data.(j) <- pair :: h.data.(j)) old.(i) done;
    for i = 0 to 2 * n - 1 do h.data.(i) <- List.rev h.data.(i) done
  let add h k v =
    let i = slot h k in
    h.data.(i) <- (k, v) :: h.data.(i); h.size <- h.size + 1;
    if h.size > 2 * Array.length h.data then grow h
  let find_opt h k = List.assoc_opt k h.data.(slot h k)
  let find h k = List.assoc k h.data.(slot h k)
  let mem h k = List.mem_assoc k h.data.(slot h k)
  let find_all h k = List.filter_map (fun (l, v) -> if compare l k = 0 then Some v else None) h.data.(slot h k)
  let remove h k =
    let i = slot h k in
    if List.mem_assoc k h.data.(i) then (h.data.(i) <- List.remove_assoc k h.data.(i); h.size <- h.size - 1)
  let replace h k v =
    let i = slot h k in
    let rec change = function
      | [] -> [] | (l, w) :: rest -> if compare l k = 0 then (k, v) :: rest else (l, w) :: change rest in
    if List.mem_assoc k h.data.(i) then h.data.(i) <- change h.data.(i) else add h k v
  let iter f h = Array.iter (fun l -> List.iter (fun (k, v) -> f k v) l) h.data
  let fold f h acc = Array.fold_left (fun acc l -> List.fold_left (fun acc (k, v) -> f k v acc) acc l) acc h.data
end
'''

# Names that only the library itself may use.
INTERNAL = frozenset("""
    text_size text_at new_bytes put freeze blit_text fill_bytes fill_fields copy_fields buffer_capacity concat_text find_text split_text
    write write_error magic is_int is_text is_float is_array
    is_function tag_of size_of field_of float_equal float_less string_equal string_compare escaped
    exception_text exception_fields uncaught uncaught_plainly structural_compare structural_equal unordered structural_less structural_less_equal
    pad digits char_text quoted_text quoted_char format_run unsafe_char
""".split())
