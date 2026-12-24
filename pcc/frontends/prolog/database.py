"""The clauses of dynamic predicates, which the running program can change.

A predicate has an array of clauses that only grows at its ends. A call sees
the clauses of its moment: every clause knows when it came and when it went,
and the array of a running call is never moved under it. A new array without
the removed clauses replaces the old one when it is full, or mostly dead.
"""
from pcc.ir.functional import Call, Field, If, Int, Make, Switch, Var

from .code import (
    CHOICES, CLAUSE, CLOCK, DATABASE, DECLARED, PREDICATES, VARIABLE, both, do, either, get, is_object, let, p, put,
)
from .machine import closure

V, I = Var, Int
# Fields of a predicate. `LOW` is the first place of the array that was ever used.
ARRAY, START, END, LOW, DEAD, NAME, ARITY, NEXT_PREDICATE = range(8)
# Fields of a clause. `GONE` is 0 while the clause is there. `GROUND` tells that no copy is needed.
HEAD, BODY, CAME, GONE, GROUND = range(5)
CALL, INSPECT, RETRACT = range(3)
ROOM = 8


def add_database(code):
    call = code.call
    field = lambda name, index: Field(V(name), index)
    change = lambda name, index, value: p("assign_field", V(name), I(index), value)
    plus = lambda value, number: p("add", value, I(number))

    code.define("database_of", ("name", "arity"), call("database_in", get(PREDICATES), V("name"), V("arity")))
    code.define("database_in", ("d", "name", "arity"), If(p("is_integer", V("d")), I(0), If(
        both(p("same_word", field("d", NAME), V("name")), p("equal", field("d", ARITY), V("arity"))), V("d"),
        call("database_in", field("d", NEXT_PREDICATE), V("name"), V("arity")))))
    code.define("new_database", ("name", "arity"), let("d", Make(DATABASE, (
        p("new_array", I(ROOM), I(0)), I(2), I(2), I(2), I(0), V("name"), V("arity"), get(PREDICATES))), do(
            put(PREDICATES, V("d")), V("d"))))
    code.define("tick", (), let("now", plus(get(CLOCK), 1), do(put(CLOCK, V("now")), V("now"))))

    # Add a clause at the end, or at the front.
    code.define("add_clause", ("d", "head", "body", "last"), let("pair", call("copy", code.make(
        ":-", V("head"), call("converted", V("body")))), let("ground", call("ground", V("pair"), I(0)), let(
            "clause", Make(CLAUSE, (field("pair", 0), field("pair", 1), call("tick"), I(0), V("ground"))), do(
                If(V("last"), If(p("equal", field("d", END), p("length", field("d", ARRAY))), call(
                    "move_clauses", V("d"), I(2)), I(0)), If(p("equal", field("d", LOW), I(0)), call(
                        "move_clauses", V("d"), plus(p("subtract", field("d", END), field("d", START)), ROOM)), I(0))),
                If(V("last"), let("end", field("d", END), do(
                    p("assign_field", field("d", ARRAY), V("end"), V("clause")),
                    change("d", END, plus(V("end"), 1)))), let("low", plus(field("d", LOW), -1), do(
                        p("assign_field", field("d", ARRAY), V("low"), V("clause")),
                        change("d", LOW, V("low")), change("d", START, V("low"))))), I(1))))))
    # A new array with `room` places before the clauses that are left, and as many after them.
    live = p("subtract", p("subtract", field("d", END), field("d", START)), field("d", DEAD))
    code.define("move_clauses", ("d", "room"), let("live", live, let("array", p("new_array", p("add", V("room"), plus(
        p("multiply", V("live"), I(2)), ROOM)), I(0)), let("end", call(
            "move_live", field("d", ARRAY), field("d", START), field("d", END), V("array"), V("room")), do(
                change("d", ARRAY, V("array")), change("d", START, V("room")), change("d", LOW, V("room")),
                change("d", END, V("end")), change("d", DEAD, I(0)))))))
    code.define("move_live", ("from", "i", "end", "to", "j"), If(p("equal", V("i"), V("end")), V("j"), let(
        "clause", p("field_at", V("from"), V("i")), let("next", plus(V("i"), 1), If(
            p("equal", field("clause", GONE), I(0)), do(
                p("assign_field", V("to"), V("j"), V("clause")),
                call("move_live", V("from"), V("next"), V("end"), V("to"), plus(V("j"), 1))),
            call("move_live", V("from"), V("next"), V("end"), V("to"), V("j")))))))
    first = p("field_at", field("d", ARRAY), field("d", START))
    code.define("remove_clause", ("d", "clause"), If(p("equal", field("clause", GONE), I(0)), do(
        change("clause", GONE, call("tick")), change("d", DEAD, plus(field("d", DEAD), 1)), call("skip_dead", V("d")),
        If(p("less", plus(live, ROOM), field("d", DEAD)), call("move_clauses", V("d"), I(2)), I(0))), I(0)))
    code.define("skip_dead", ("d",), If(p("equal", field("d", START), field("d", END)), I(0), If(
        p("equal", Field(first, GONE), I(0)), I(0), do(
            change("d", START, plus(field("d", START), 1)), change("d", DEAD, plus(field("d", DEAD), -1)),
            call("skip_dead", V("d"))))))

    # The first clause from i on that a call at the time `now` sees and that can match, or -1.
    seen = both(p("less_equal", field("clause", CAME), V("now")), either(
        p("equal", field("clause", GONE), I(0)), p("less", V("now"), field("clause", GONE))))
    code.define("next_clause", ("array", "i", "end", "now", "goal"), If(p("equal", V("i"), V("end")), I(-1), let(
        "clause", p("field_at", V("array"), V("i")), If(
            both(seen, call("can_match", field("clause", HEAD), V("goal"))), V("i"),
            call("next_clause", V("array"), plus(V("i"), 1), V("end"), V("now"), V("goal"))))))
    code.define("can_match", ("a", "b"), If(both(is_object("a"), call("compound/1", V("b"))), let(
        "a", call("deref", call("first_argument", V("a"))), let("b", call("deref", call("first_argument", V("b"))), If(
            either(p("same_word", V("a"), V("b")), both(is_object("a"), is_object("b"))), either(
                either(is_variable("a"), is_variable("b")), If(is_object("a"), p(
                    "equal", p("tag", V("a")), p("tag", V("b"))), I(1))),
            either(is_variable("a"), is_variable("b"))))), I(1)))
    code.define("first_argument", ("t",), p("field_at", V("t"), If(p("is_array", V("t")), I(1), I(0))))

    # Mode CALL runs the body, INSPECT unifies it, and RETRACT also removes the clause.
    code.define("use_clauses", ("d", "goal", "body", "mode", "k"), let("array", field("d", ARRAY), let(
        "now", get(CLOCK), let("i", call(
            "next_clause", V("array"), field("d", START), field("d", END), V("now"), V("goal")), If(
                p("less", V("i"), I(0)), call("fail"), call(
                    "use_clause", V("array"), V("i"), field("d", END), V("now"), V("goal"), Make(CLAUSE, (
                        V("body"), V("mode"), V("d"), V("k")))))))))
    # The last parameter holds what stays the same from clause to clause.
    code.define("use_clause", ("array", "i", "end", "now", "goal", "use"), let("barrier", get(CHOICES), let(
        "next", call("next_clause", V("array"), plus(V("i"), 1), V("end"), V("now"), V("goal")), let(
            "clause", p("field_at", V("array"), V("i")), do(
                If(p("less", V("next"), I(0)), I(0), call("push", closure(call(
                    "use_clause", V("array"), V("next"), V("end"), V("now"), V("goal"), V("use"))))),
                let("pair", code.make(":-", field("clause", HEAD), field("clause", BODY)), let(
                    "pair", If(field("clause", GROUND), V("pair"), call("copy", V("pair"))), If(
                        call("unify", V("goal"), field("pair", 0)), If(
                            p("equal", field("use", 1), I(CALL)), run_body(code, field("pair", 1), field("use", 3)), If(
                                call("unify", field("use", 0), field("pair", 1)), do(
                                    If(p("equal", field("use", 1), I(RETRACT)), call(
                                        "remove_clause", field("use", 2), V("clause")), I(0)),
                                    Call(field("use", 3), ())), call("fail"))), call("fail")))))))))

    code.define("$database/2", ("goal",), let("goal", call("deref", V("goal")), call(
        "database_of", call("name", V("goal")), call("arity", V("goal")))))
    code.define("$new_database/2", ("goal",), let("goal", call("deref", V("goal")), call(
        "new_database", call("name", V("goal")), call("arity", V("goal")))))
    code.define("$add_clause/4", ("d", "head", "body", "last"), call(
        "add_clause", call("deref", V("d")), V("head"), V("body"), call("deref", V("last"))))
    for name, mode in (("$inspect", INSPECT), ("$retract", RETRACT)):
        code.define(f"{name}/3", ("d", "head", "body", "k"), call(
            "use_clauses", call("deref", V("d")), call("deref", V("head")), V("body"), I(mode), V("k")))
    # The predicates that the file declares have numbers, and calls of them need no search.
    declared = p("field_at", get(DECLARED), V("index"))
    code.define("declare", ("index", "name", "arity"), p(
        "assign_field", get(DECLARED), V("index"), call("new_database", V("name"), V("arity"))))
    code.define("load_clause", ("index", "pair"), call(
        "add_clause", declared, field("pair", 0), field("pair", 1), I(1)))
    code.define("call_declared", ("index", "goal", "k"), call(
        "use_clauses", declared, V("goal"), I(0), I(CALL), V("k")))
    # A goal without static clauses: another part of the program may have added some.
    code.define("call_added", ("goal", "k"), let("name", call("name", V("goal")), let(
        "arity", call("arity", V("goal")), let("d", call("database_of", V("name"), V("arity")), If(
            p("is_integer", V("d")), call("unknown_goal", V("name"), V("arity")), call(
                "use_clauses", V("d"), V("goal"), I(0), I(CALL), V("k")))))))


def run_body(code, body, k):
    """A fact needs no interpreter."""
    return let("rest", code.call("deref", body), Switch(V("rest"), ((code.atom_key("true"), Call(k, ())),), code.call(
        "solve", V("rest"), V("barrier"), k)))


def is_variable(name):
    return Switch(V(name), ((("tag", VARIABLE), I(1)),), I(0))
