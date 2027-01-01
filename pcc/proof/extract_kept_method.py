"""Read what a method object is and what a call of it gives its function.

``python -m pcc.proof.extract_kept_method`` checks the functions of ``py_func.py``
that make and call a method, and what the collector and the end of a function
object do with its words, against the texts below, and prints
``pcc/proof/kept_method_source.py``. A test repeats this.

This translator is trusted. The places of the words, ``{..}`` in a text, are read
from the source and stand in the model. Any other statement is refused.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.extract_attr_load import lines, module_of, numbers_in, texts
from pcc.proof.ways import RUNTIME, Unsupported, functions_of

SOURCE = "py_func.py"
COLLECTOR = "freestanding_gc_object_slots.py"

NEW = '''
py_incref(callable_obj)
fn = pcc_gc_alloc(96, PY_TYPE_FUNC, 0)
if ptr_is_null(fn) != 0:
    py_decref(callable_obj)
    return _func_runtime_error_if_unset(cstr('method'), cstr('method allocation failed'))
store_ptr(fn, 16, null())
store_ptr(fn, 24, null())
store_ptr(fn, 32, null())
store_ptr(fn, 40, null())
store_ptr(fn, 48, null())
store_ptr(fn, _FUNC_ENTRY_OFFSET, entry)
store_ptr(fn, 72, name)
store_ptr(fn, 88, null())
store_ptr(fn, _FUNC_CALLABLE_OFFSET, callable_obj)
py_incref(receiver)
store_ptr(fn, _FUNC_RECEIVER_OFFSET, receiver)
store_i32(fn, PYOBJECTHEADER_FLAGS_OFFSET, load_i32(fn, PYOBJECTHEADER_FLAGS_OFFSET) | PY_FLAG_FUNC_TRANSPARENT_CALL)
py_gc_track(fn)
return fn
'''
TEXTS = {
    "_new_method": NEW,
    "pcc_bind_function": '''
own_name = load_ptr(function, 72)
return _new_method(function_addr('pcc_bound_function_entry'), function, receiver, name if ptr_is_null(own_name) != 0 else own_name)
''',
    "pcc_bind_object": '''
if ptr_is_null(_checked_func(callable_obj)) == 0 and _is_bound_method(callable_obj) == 0:
    return pcc_bind_function(callable_obj, receiver, name)
return _new_method(function_addr('pcc_bound_object_entry'), callable_obj, receiver, name)
''',
    "py_instance_bind_method": '''
if ptr_is_null(method) != 0 or ptr_is_null(receiver) != 0:
    return null()
if is_tagged_int(method) != 0 or pcc_gc_pointer_is_managed(method) != 0:
    return pcc_bind_object(method, receiver, name)
bound = _new_method(function_addr('pcc_bound_address_entry'), null(), receiver, name)
if ptr_is_null(bound) == 0:
    store_ptr(bound, _FUNC_ADDRESS_OFFSET, method)
return bound
''',
    "_called_function": '''
if _is_method_of_function(fn) != 0:
    return load_ptr(fn, _FUNC_CALLABLE_OFFSET)
return fn
''',
    "_call_other_method": '''
full = _receiver_and(load_ptr(bound, _FUNC_RECEIVER_OFFSET), args)
if ptr_is_null(full) != 0:
    return null()
py_incref(bound)
if ptr_eq(load_ptr(bound, _FUNC_ENTRY_OFFSET), function_addr('pcc_bound_object_entry')) != 0:
    result = py_obj_call(load_ptr(bound, _FUNC_CALLABLE_OFFSET), full, kwargs)
else:
    result = _call_c_method(load_ptr(bound, _FUNC_ADDRESS_OFFSET), full, kwargs)
if ptr_is_null(result) != 0:
    _func_runtime_error_if_unset(cstr('method'), cstr('class callback returned NULL without setting an exception'))
py_decref(bound)
py_decref(full)
return result
''',
}
#: The tuple for a binder. {first} and {rest} are the places of the receiver and of the first item.
TUPLE = '''
count: int = 0
if _is_none_or_null(args) == 0:
    count = py_tuple_len(args)
full = py_tuple_new(count + 1)
if ptr_is_null(full) != 0:
    return _func_runtime_error_if_unset(cstr('method'), cstr('a method could not make its argument tuple'))
py_tuple_set_item(full, {first}, receiver)
index: int = 0
while index < count:
    py_tuple_set_item(full, {rest}, _tuple_borrow_known(args, index))
    index = index + 1
return full
'''
#: The frame of a call with up to two values after the first one.
SHORT = '''
frame = stack_alloc(5 * C_POINTER_SIZE)
store_ptr(frame, ({captures}) * C_POINTER_SIZE, _tuple_borrow_known(load_ptr(function, 64), 0))
store_ptr(frame, ({receiver}) * C_POINTER_SIZE, load_ptr(method, _FUNC_RECEIVER_OFFSET))
store_ptr(frame, ({first}) * C_POINTER_SIZE, first)
if n > 0:
    store_ptr(frame, ({second}) * C_POINTER_SIZE, load_ptr(load_ptr(sources, 0), 0))
if n > 1:
    store_ptr(frame, ({third}) * C_POINTER_SIZE, load_ptr(load_ptr(sources, C_POINTER_SIZE), 0))
result = _enter_vector(entry, frame)
if ptr_is_null(result) != 0:
    _func_runtime_error_if_unset(load_ptr(function, 72), cstr('compiled native function returned NULL without exception'))
return result
'''
#: Where it is taken: as many values as the function of the method has formals after its receiver.
TAKEN = '''
if n < 3 and _is_method_of_function(method) != 0:
    function = load_ptr(method, _FUNC_CALLABLE_OFFSET)
    entry = _plain_entry(function, given + 1)
    if ptr_is_null(entry) == 0:
        store_i64(handled_out, 0, 1)
        return _call_plain_method(method, function, entry, self_obj, sources, n)
return _vector_call_bound(method, self_obj, null(), sources, n, null(), handled_out)
'''
#: The same words in _vector_call_bound. extract_keyword_words.py has the rest of that function.
GENERAL = (
    '''
if (roles & PY_FLAG_FUNC_TRANSPARENT_CALL) != 0:
    if _is_method_of_function(function) == 0:
        return null()
    receiver = load_ptr(function, _FUNC_RECEIVER_OFFSET)
    function = load_ptr(function, _FUNC_CALLABLE_OFFSET)
    roles = load_i32(function, PYOBJECTHEADER_FLAGS_OFFSET)
    if (roles & (PY_FLAG_FUNC_TRANSPARENT_CALL | PY_FLAG_FUNC_AUTO_PARK | PY_FLAG_FUNC_CONTINUATION_FACTORY)) != 0:
        return null()
''', '''
first: int = 0
if ptr_is_null(receiver) == 0:
    first = 1
if ptr_is_null(self_obj) == 0:
    first = first + 1
given: int = first + n
''', '''
store_ptr(frame, ({captures}) * C_POINTER_SIZE, _tuple_borrow_known(captures, 0))
if ptr_is_null(receiver) == 0 and given > 0:
    store_ptr(frame, ({receiver}) * C_POINTER_SIZE, receiver)
if ptr_is_null(self_obj) == 0 and first <= given:
    store_ptr(frame, ({first}) * C_POINTER_SIZE, self_obj)
index: int = 0
while index < n:
    if ptr_is_null(sources) != 0:
        value = _tuple_borrow_known(args, index)
    else:
        value = load_ptr(load_ptr(sources, index * C_POINTER_SIZE), 0)
    if ptr_is_null(value) != 0:
        pcc_gc_frame_leave(frame)
        return null()
    if first + index < given:
        store_ptr(frame, ({rest}) * C_POINTER_SIZE, value)
    index = index + 1
''')
#: The call that binds a tuple: the one of the function of a method gets the receiver in front.
BINDS = '''
if ptr_eq(called, fn) == 0:
    args = _receiver_and(load_ptr(fn, _FUNC_RECEIVER_OFFSET), args_tuple)
    store_ptr(slots, 48, args)
    made_args = 1
    if ptr_is_null(args):
        return
elif _is_none_or_null(args) != 0:
    args = py_tuple_new(0)
    store_ptr(slots, 48, args)
    made_args = 1
    if ptr_is_null(args):
        _func_runtime_error_if_unset(cstr('py_tuple_new'), cstr('native function could not create its argument tuple'))
        return
'''


def ordered(function, writer, target):
    """The places of ``target`` that ``writer`` writes to, as the source spells them and in its order."""
    calls = [
        node for node in ast.walk(function)
        if isinstance(node, ast.Call) and ast.unparse(node.func) == writer and ast.unparse(node.args[0]) == target
    ]
    return [ast.unparse(node.args[1]) for node in sorted(calls, key=lambda node: (node.lineno, node.col_offset))]


def words_of(places):
    """Without the size of a word."""
    found = []
    for place in places:
        node = ast.parse(place, mode="eval").body
        if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult) and ast.unparse(node.right) == "C_POINTER_SIZE"):
            raise Unsupported(place)
        found.append(ast.unparse(node.left))
    return found


def number(text, names):
    """A place as a number, with numbers for the names of the source."""
    return eval(compile(ast.parse(text, mode="eval"), "<place>", "eval"), {"__builtins__": {}}, names)  # noqa: S307


def inside(function, wanted):
    """Whether the function has these statements one after the other, at any depth."""
    wanted = texts(wanted)
    for node in ast.walk(function):
        for field in ("body", "orelse"):
            here = getattr(node, field, None)
            if isinstance(here, list):
                found = [ast.unparse(line) for line in here]
                if any(found[at:at + len(wanted)] == wanted for at in range(len(found))):
                    return True
    return False


def words(places):
    return "[" + ", ".join(str(place) for place in places) + "]"


def object_words(new, numbers):
    """The words of a new method that have the object in ``callable_obj`` and the one in ``receiver``."""
    found = {}
    for node in ast.walk(new):
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "store_ptr" and isinstance(node.args[2], ast.Name):
            found[node.args[2].id] = number(ast.unparse(node.args[1]), numbers)
    return found["callable_obj"], found["receiver"]


def visited(root):
    """The words of a function object that the collector goes to."""
    body = functions_of(root, COLLECTOR)["_visit_fixed_owner_slots"].body
    for line in body:
        if isinstance(line, ast.If) and ast.unparse(line.test) == "tag == abi_constant('object.type.func')":
            *visits, last = line.body
            offsets = [node.value.args[1].value for node in visits]
            if [ast.unparse(node) for node in visits] != [f"_visit_slot(o, {at}, 1, visitor, context)" for at in offsets] or ast.unparse(last) != "return 1":
                raise Unsupported("_visit_fixed_owner_slots")
            return offsets
    raise Unsupported("_visit_fixed_owner_slots")


def released(function):
    """The words of a function object whose references its end gives back."""
    named, gone = {}, []
    *rest, last = lines(function.body)
    for line in rest:
        node = ast.parse(line).body[0]
        if isinstance(node, ast.Assign):
            at = node.value.args[1].args[1].value
            if ast.unparse(node.value) != f"pcc_gc_load_ptr(o, ptr_add(o, {at}))":
                raise Unsupported("py_dealloc_func")
            named[node.targets[0].id] = at
            continue
        if isinstance(node, ast.If) and len(node.body) == 1 and not node.orelse:
            name = ast.unparse(node.test).removeprefix("ptr_is_null(").removesuffix(") == 0")
            node = node.body[0]
            if ast.unparse(node) != f"py_decref({name})":
                raise Unsupported("py_dealloc_func")
        text = ast.unparse(node)
        name = text.removeprefix("py_decref(").removesuffix(")")
        if name not in named:
            raise Unsupported("py_dealloc_func")
        gone.append(named[name])
    if last != "pcc_gc_free_object_memory(o)":
        raise Unsupported("py_dealloc_func")
    return gone


def translate(root=RUNTIME):
    functions, numbers = functions_of(root, SOURCE), numbers_in(module_of(root, SOURCE))
    for name, wanted in TEXTS.items():
        if lines(functions[name].body) != texts(wanted):
            raise Unsupported(name)
    first, rest = ordered(functions["_receiver_and"], "py_tuple_set_item", "full")
    if lines(functions["_receiver_and"].body) != texts(TUPLE.format(first=first, rest=rest)):
        raise Unsupported("_receiver_and")
    short = words_of(ordered(functions["_call_plain_method"], "store_ptr", "frame"))
    names = ("captures", "receiver", "first", "second", "third")
    if len(short) != len(names) or lines(functions["_call_plain_method"].body) != texts(SHORT.format(**dict(zip(names, short)))):
        raise Unsupported("_call_plain_method")
    bound = functions["_vector_call_bound"]
    names = ("captures", "receiver", "first", "rest")
    general = words_of(ordered(bound, "store_ptr", "frame"))[:len(names)]
    places = dict(zip(names, general))
    if not all(inside(bound, part.format(**places)) for part in GENERAL):
        raise Unsupported("_vector_call_bound")
    if not inside(functions["py_func_try_vector_call_method_roots"], TAKEN):
        raise Unsupported("py_func_try_vector_call_method_roots")
    if not inside(functions["_func_call_kwargs_body"], BINDS):
        raise Unsupported("_func_call_kwargs_body")
    callable_at, receiver_at = object_words(functions["_new_method"], numbers)
    short_at = [number(place, numbers) for place in short]
    general_at = {name: number(places[name], {**numbers, "first": 2, "index": 0}) for name in names}
    return MODEL.format(
        tuple_first=number(first, {}), tuple_rest=number(rest, {"index": 0}),
        captures=short_at[0], receiver=short_at[1], first=short_at[2], second=short_at[3], third=short_at[4],
        general_captures=general_at["captures"], general_receiver=general_at["receiver"], general_first=general_at["first"],
        general_rest=general_at["rest"], general_alone=number(places["rest"], {**numbers, "first": 1, "index": 0}),
        callable_at=callable_at, receiver_at=receiver_at, address_at=numbers["_FUNC_ADDRESS_OFFSET"],
        visited=words(visited(root)), released=words(released(functions["py_dealloc_func"])),
    )


MODEL = '''"""What a method object holds and the words that a call of it gives, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_kept_method``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def put(frame: Fn[Nat, Nat], place: Nat, value: Nat) -> Fn[Nat, Nat]:
    return lambda other: value if other == place else frame(other)


def copied(frame: Fn[Nat, Nat], place: Nat, values: list[Nat]) -> Fn[Nat, Nat]:
    """A loop that writes one value after the other, from ``place`` on."""
    match values:
        case []:
            return frame
        case [value, *rest]:
            return copied(put(frame, place, value), place + 1, rest)


def in_a_tuple(items: Fn[Nat, Nat], receiver: Nat, given: list[Nat]) -> Fn[Nat, Nat]:
    """``_receiver_and``: the arguments for a binder."""
    return copied(put(items, {tuple_first}, receiver), {tuple_rest}, given)


def in_a_frame(frame: Fn[Nat, Nat], captures: Nat, receiver: Nat, first: Nat, rest: list[Nat]) -> Fn[Nat, Nat]:
    """``_vector_call_bound`` for a method, where the first value comes apart from the others."""
    return copied(put(put(put(frame, {general_captures}, captures), {general_receiver}, receiver), {general_first}, first), {general_rest}, rest)


def in_a_frame_alone(frame: Fn[Nat, Nat], captures: Nat, receiver: Nat, given: list[Nat]) -> Fn[Nat, Nat]:
    """The same where all values come together."""
    return copied(put(put(frame, {general_captures}, captures), {general_receiver}, receiver), {general_alone}, given)


def in_a_short_frame(frame: Fn[Nat, Nat], captures: Nat, receiver: Nat, given: list[Nat]) -> Fn[Nat, Nat]:
    """``_call_plain_method``, which gets three values at most. Without one, ``first`` is NULL."""
    match given:
        case []:
            return put(put(put(frame, {captures}, captures), {receiver}, receiver), {first}, 0)
        case [first]:
            return put(put(put(frame, {captures}, captures), {receiver}, receiver), {first}, first)
        case [first, second]:
            return put(put(put(put(frame, {captures}, captures), {receiver}, receiver), {first}, first), {second}, second)
        case [first, second, third, *_]:
            return put(put(put(put(put(frame, {captures}, captures), {receiver}, receiver), {first}, first), {second}, second), {third}, third)


def holds_an_object(address: Bool, offset: Nat) -> Bool:
    """Whether this word of a new method has an object. ``address``: the method is one of a C function, which is none."""
    return offset == {receiver_at} or (offset == {callable_at} and not address)


def taken(address: Bool) -> list[Nat]:
    """The words for which ``_new_method`` takes a reference."""
    return [{receiver_at}] if address else [{callable_at}, {receiver_at}]


def code_at() -> Nat:
    """The word with the address of a C function."""
    return {address_at}


def visited() -> list[Nat]:
    """The words of a function object that the collector goes to."""
    return {visited}


def released() -> list[Nat]:
    """The words whose references ``py_dealloc_func`` gives back."""
    return {released}
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
