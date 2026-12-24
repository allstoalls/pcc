"""Goals that are terms of the running program: call/N.

Such a goal can name every predicate of the file, and every builtin or library
predicate that the file sees. Only those are compiled that a term of the
program can name. If the program makes such a name from text at run time, it
stops and says so.
"""
from pcc.ir.functional import Call, Field, If, Int, Make, Switch, Text, Var
from pcc.frontends.source_tree import Node, Position

from .code import CHOICES, PACK, VARIABLE, both, do, get, let, p, stop
from .control import CONTROL
from .machine import closure
from .modules import Predicate
from .unsupported import UNSUPPORTED

V, I = Var, Int
# The constructs that share the cut of the goal around them.
INTERPRETED = frozenset(((",", 2), (";", 2), ("->", 2), ("!", 0), (":", 2)))
MOST_ADDED = 8  # Arguments that call/N can add.


def add_calls(program):
    """The functions that call a term. They mention names, which can bring in more predicates."""
    code = program.code
    for name, _ in program.user.predicates:
        code.atom_key(name)
    add_interpreter(code)
    found, entries = {}, dict(callable_names(program))
    while True:
        before = len(found), len(code.atoms), len(code.functors)
        possible = possible_goals(program, entries)
        for key, entry in entries.items():
            if key not in found and key in possible:
                found[key] = program.require(wrapped(program, key, entry))
        program.compile_needed()
        if (len(found), len(code.atoms), len(code.functors)) == before:
            break
    fields = lambda count: (Field(V("goal"), index) for index in range(count))
    cases = [(code.tag(*key) if key[1] else code.atom_key(key[0]), code.call(function, *fields(key[1]), V("k")))
             for key, function in found.items()]
    for count in range(2, MOST_ADDED + 2):
        if ("call", count) in code.functors:
            cases.append((code.tag("call", count), code.call("call/1", code.call(
                "extend", Field(V("goal"), 0), Make(PACK, tuple(fields(count))[1:])), V("k"))))
    unknown = code.call("call_added", V("goal"), V("k")) if program.changes else code.call(
        "unknown_goal", code.call("name", V("goal")), code.call("arity", V("goal")))
    code.define("run", ("goal", "k"), Switch(V("goal"), tuple(cases), unknown))
    for count in sorted(program.calls - {1}):
        add_call(code, count - 1, found)
    static = {key for key in entries if key not in user_dynamic(program)} | INTERPRETED | {
        key for key, reason in UNSUPPORTED.items() if reason != "prolog.unsupported.library-predicate"}
    add_unknown_goal(code, (entries.keys() | UNSUPPORTED.keys()) - found.keys(), static)
    add_qualified(program)


def user_dynamic(program):
    return {key for key, predicate in program.user.predicates.items() if predicate.dynamic}


def possible_goals(program, entries):
    """The keys that a term of the program can have after call/N has added its arguments."""
    code, builtins = program.code, program.builtins.predicates
    if any(builtins[key].function is not None for key in (("functor", 3), ("=..", 2))):
        return {key for key in entries if key[0] in code.atoms or len(key[0]) == 1}
    # A goal call(G, A) can get more arguments itself.
    nested = [arity - 1 for name, arity in code.functors if name == "call" and arity > 1]
    most = max(arity for _, arity in entries)
    added = {0, *(count - 1 for count in program.calls)}
    pending = list(added)
    while pending:
        count = pending.pop()
        for more in nested:
            if count + more <= most and count + more not in added:
                added.add(count + more)
                pending.append(count + more)
    return {(name, arity) for name, arity in entries for held in range(arity + 1) if arity - held in added and (
        (name, held) in code.functors if held else name in code.atoms or len(name) == 1)}


def callable_names(program):
    """The predicates that a goal can name, as the file sees them."""
    user = program.user
    for key in dict.fromkeys((*user.predicates, *user.imports, *program.protected())):
        if key not in INTERPRETED and (key[0] != "call" or key[1] == 1):
            yield key, user.lookup(key)
    # Grammar bodies that are only known at run time call it.
    phrase = "phrase", 3
    if "dcgs" in program.libraries and user.lookup(phrase) is None:
        yield phrase, program.libraries["dcgs"].predicates[phrase]


def wrapped(program, key, entry):
    """A predicate for the call of a builtin: its only clause is the builtin itself."""
    if isinstance(entry, Predicate):
        return entry
    position = Position("builtin", 1, 1)
    names = [Node("var", position, f"A{index}") for index in range(key[1])]
    predicate = Predicate(program.builtins, key[0] + " as a predicate", key[1])
    goal = Node("compound" if names else "atom", position, key[0], names)
    predicate.clauses.append(program.builtins.numbered(names, [goal], position))
    return predicate


def add_call(code, extra, functions):
    """call/N: predicates get the added arguments without a term for the whole goal."""
    added = [f"x{index}" for index in range(extra)]
    cases = []
    for (name, arity), function in functions.items():
        held = arity - extra
        if held == 0 or held > 0 and (name, held) in code.functors:
            key = code.tag(name, held) if held else code.atom_key(name)
            cases.append((key, code.call(function, *(Field(V("goal"), index) for index in range(held)),
                                         *map(V, added), V("k"))))
    general = code.call("call/1", code.call("extend", V("goal"), Make(PACK, tuple(map(V, added)))), V("k"))
    cases.append((("tag", VARIABLE), do(code.call(
        "instantiation_error", code.atom("call"), I(extra + 1)), code.call("throw_waiting"))))
    code.define(f"call/{extra + 1}", ("goal", *added, "k"), let("goal", code.call(
        "deref", V("goal")), Switch(V("goal"), tuple(cases), general)))


def lines(keys):
    return Text("".join(sorted(f"{name}/{arity}\n" for name, arity in keys)).encode("utf-8"))


def add_unknown_goal(code, hidden, static):
    """No predicate has this name, or it was not compiled."""
    call = code.call
    message = Text(b"pcc: this goal is not supported, or it was made from text and no term of the program names it: ")
    indicator = call("concatenated", call("concatenated", call("atom_text", V("name")), Text(b"/")), call(
        "integer_text", V("arity")))
    code.define("unknown_goal", ("name", "arity"), let("text", indicator, If(
        call("listed", lines(hidden), I(0), V("text"), I(0)), do(
            call("flush"), p("write_error", message), p("write_error", V("text")), stop("\n")),
        call("unknown_procedure", V("name"), V("arity")))))
    code.define("$is_static/1", ("goal",), let("goal", call("deref", V("goal")), let("name", call(
        "name", V("goal")), let("arity", call("arity", V("goal")), call(
            "listed", lines(static), I(0), indicator, I(0))))))
    # Whether a line of the names from i on is the text.
    ends = p("equal", p("text_byte", V("names"), V("i")), I(10))
    code.define("listed", ("names", "i", "text", "j"), If(p("equal", V("i"), p("length", V("names"))), I(0), If(
        p("equal", V("j"), p("length", V("text"))), If(ends, I(1), call("next_line", V("names"), V("i"), V("text"))),
        If(p("equal", p("text_byte", V("names"), V("i")), p("text_byte", V("text"), V("j"))), call(
            "listed", V("names"), p("add", V("i"), I(1)), V("text"), p("add", V("j"), I(1))),
           call("next_line", V("names"), V("i"), V("text"))))))
    code.define("next_line", ("names", "i", "text"), let("after", p("add", V("i"), I(1)), If(
        ends, call("listed", V("names"), V("after"), V("text"), I(0)), call(
            "next_line", V("names"), V("after"), V("text")))))


def add_qualified(program):
    """Module:Goal. Names mean what they mean in the file, so a goal that means something else stops the program."""
    code, user = program.code, program.user
    others = {}
    for module in program.libraries.values():
        for key in (*program.exported(module), *(key for key in CONTROL if module is program.builtins)):
            if user.lookup(key) not in (module.lookup(key), None) or user.lookup(key) is None:
                if key[1] == 0 and (key[0] in code.atoms or len(key[0]) == 1):
                    others[code.atom_key(key[0])] = I(1)
                elif key in code.functors:
                    others[code.tag(*key)] = I(1)
    call = code.call
    different = Switch(call("deref", V("goal")), tuple(others.items()), I(0)) if others else I(0)
    code.define("solve_qualified", ("module", "goal", "barrier", "k"), let("module", call("deref", V("module")), If(
        both(negated_same(V("module"), code.atom("user")), different), do(call("flush"), stop(
            "pcc: Module:Goal names a predicate that the file does not import\n")),
        call("solve", V("goal"), V("barrier"), V("k")))))


def negated_same(left, right):
    return If(p("same_word", left, right), I(0), I(1))


def add_interpreter(code):
    """call/1 for the control constructs, whose parts share one barrier for the cut."""
    call = code.call
    left, right = Field(V("goal"), 0), Field(V("goal"), 1)
    error = lambda body: do(body, call("throw_waiting"))
    unbound = error(call("instantiation_error", code.atom("call"), I(1)))
    code.define("call/1", ("goal", "k"), let("goal", call("deref", V("goal")), Switch(V("goal"), (
        (("tag", VARIABLE), unbound),), let("kind", call("is_body", V("goal")), If(V("kind"), call(
            "solve", If(p("bit_and", V("kind"), I(2)), call("converted", V("goal")), V("goal")), get(CHOICES), V("k")),
            error(call("type_error", code.atom("callable"), V("goal"), code.atom("call"), I(1))))))))
    # 0 when a part is no goal. 2 when a part is a variable: a cut that it gets later is local to it, so the
    # variable must become call(Variable) before the goal runs.
    both_parts = let("first", call("is_body", left), If(V("first"), let("second", call("is_body", right), If(
        V("second"), p("bit_or", V("first"), V("second")), I(0))), I(0)))
    code.define("is_body", ("goal",), let("goal", call("deref", V("goal")), Switch(V("goal"), (
        (("tag", VARIABLE), I(2)), *((code.tag(name, 2), both_parts) for name in (",", ";", "->")),
        (code.tag(":", 2), If(call("is_body", right), I(1), I(0)))), call("callable/1", V("goal")))))
    code.define("$is_body/1", ("goal",), If(call("is_body", V("goal")), I(1), I(0)))
    code.define("converted", ("goal",), let("goal", call("deref", V("goal")), Switch(V("goal"), (
        (("tag", VARIABLE), code.make("call", V("goal"))), *((code.tag(name, 2), code.make(
            name, call("converted", left), call("converted", right))) for name in (",", ";", "->"))), V("goal"))))
    solve = lambda goal, k: call("solve", goal, V("barrier"), k)
    otherwise = lambda goal: call("push", closure(solve(goal, V("k"))))

    def condition(alternative, test, then):
        """The choice points of the test go when it succeeds, and the alternative with them."""
        return let("before", get(CHOICES), do(alternative, call("solve", test, get(CHOICES), closure(
            do(call("cut", V("before")), solve(then, V("k")))))))

    arrow = code.tag("->", 2)
    choice = let("first", call("deref", left), Switch(V("first"), (
        (arrow, condition(otherwise(right), Field(V("first"), 0), Field(V("first"), 1))),
    ), do(otherwise(right), solve(V("first"), V("k")))))
    code.define("solve", ("goal", "barrier", "k"), let("goal", call("deref", V("goal")), Switch(V("goal"), (
        (("tag", VARIABLE), unbound),
        (code.tag(",", 2), solve(left, closure(solve(right, V("k"))))),
        (code.atom_key("!"), do(call("cut", V("barrier")), Call(V("k"), ()))),
        (arrow, condition(call("push", closure(call("fail"))), left, right)),
        (code.tag(";", 2), choice),
        (code.tag(":", 2), call("solve_qualified", left, right, V("barrier"), V("k")))),
        call("run", V("goal"), V("k")))))
    # A goal with more arguments, as a new term.
    first = lambda name: If(p("is_array", V(name)), I(1), I(0))
    longer = let("arity", call("arity", V("goal")), let("more", p("field_count", V("extra")), let(
        "result", call("compound", call("name", V("goal")), p("add", V("arity"), V("more"))), let(
            "start", first("result"), do(
                call("move_arguments", V("goal"), first("goal"), V("result"), V("start"), V("arity")),
                call("move_arguments", V("extra"), I(0), V("result"), p("add", V("start"), V("arity")), V("more")),
                V("result"))))))
    code.define("extend", ("goal", "extra"), let("goal", call("deref", V("goal")), If(
        call("callable/1", V("goal")), Switch(V("goal"), ((code.tag(":", 2), code.make(
            ":", left, call("extend", right, V("extra")))),), longer), V("goal"))))
    code.define("move_arguments", ("from", "i", "to", "j", "n"), If(p("equal", V("n"), I(0)), I(0), do(
        p("assign_field", V("to"), V("j"), p("field_at", V("from"), V("i"))), call(
            "move_arguments", V("from"), p("add", V("i"), I(1)), V("to"), p("add", V("j"), I(1)), p(
                "subtract", V("n"), I(1))))))
