"""Builtins written as terms: tests, functions of values, and the entries of the machine.

A test gives 0 or 1. The last argument of a value builtin is its result, which
the caller unifies. Both can give a signal instead. The names with a dollar
sign serve the library, which checks their arguments.
"""
from dataclasses import dataclass

from pcc.ir.functional import Field, Float, If, Int, Make, Stop, Switch, Text, Var

from .code import (
    BUFFER, CELL, CHAR, CHOICE, CHOICES, DECLARED, DESCRIPTOR, LAST, MARK, OPERATORS, PREFIX, PROBLEMS, SERIAL, STATE,
    STATE_SIZE, TRAIL, VARIABLE, both, do, either, get, is_kind, is_object, let, negate, p, put, stop,
    switch,
)
from .database import add_database
from .operators import INFIX_TYPES, INITIAL_OPERATORS
from .texts import CAPACITY

V, I = Var, Int


@dataclass(frozen=True)
class Builtin:
    name: str
    arity: int
    kind: str  # "test", "value" or "call"; the function of a call takes the continuation as its last argument.
    signals: bool = False  # Whether it can fail or raise an error, apart from the 0 of a test.
    binds: bool = False  # Whether it can bind variables of its arguments.

    @property
    def function(self):
        return f"{self.name}/{self.arity}"


BUILTINS = {}


def builtin(name, arity, kind, **options):
    BUILTINS[name, arity] = Builtin(name, arity, kind, **options)


for _name in ("var", "nonvar", "integer", "float", "number", "atom", "atomic", "compound", "callable", "ground",
              "$is_list", "$is_character"):
    builtin(_name, 1, "test")
for _name in ("==", "\\==", "@<", "@=<", "@>", "@>=", "\\="):
    builtin(_name, 2, "test")
builtin("$can_be_list", 3, "test", signals=True)
builtin("$collect", 2, "test")
for _name in ("$put", "$put_token", "$put_quoted", "$put_codes", "$halt"):
    builtin(_name, 1, "test")
builtin("nl", 0, "test")
for _name in ("$start_term", "$to_errors", "$after_prefix", "$prefix_was_last", "$needs_space", "$stop_reading"):
    builtin(_name, 0, "test")
for _name, _arity in (("$collector", 1), ("$collected", 2), ("$name", 2), ("$arity", 2), ("$compound", 3),
                      ("$argument", 3), ("$compare", 3), ("$copy", 2), ("$text_chars", 2), ("$text_codes", 2),
                      ("$atom_length", 2), ("$atom_of", 2), ("$code_of", 2), ("$character_of", 2), ("$serial", 2),
                      ("$list_end", 2), ("$list_size", 2), ("$sort", 3), ("$variables", 2), ("$set_operators", 2),
                      ("$operators", 1), ("$join", 3), ("$part", 4), ("$float_parts", 2), ("$counter", 2),
                      ("$increment", 2), ("$counted", 2)):
    builtin(_name, _arity, "value")
for _name, _arity in (("$database", 2), ("$new_database", 2)):
    builtin(_name, _arity, "value")
builtin("$add_clause", 4, "test")
builtin("$is_static", 1, "test")
builtin("$is_body", 1, "test")
builtin("$inspect", 3, "call")
builtin("$retract", 3, "call")
builtin("throw", 1, "call")
for _count in range(1, 10):
    builtin("call", _count, "call")


def add_builtins(code):
    tests(code)
    values(code)
    output(code)
    lists(code)
    entries(code)
    add_database(code)


def tests(code):
    call = code.call

    def test(name, body):
        """`x` is dereferenced."""
        code.define(f"{name}/1", ("x",), let("x", call("deref", V("x")), body))

    constant = p("not_equal", p("special_kind", V("x")), I(-1))
    number = either(p("is_integer", V("x")), p("is_float", V("x")))
    compound = Switch(V("x"), ((("tag", VARIABLE), I(0)),), If(is_object("x"), negate(p("is_float", V("x"))), I(0)))
    test("var", Switch(V("x"), ((("tag", VARIABLE), I(1)),), I(0)))
    test("nonvar", Switch(V("x"), ((("tag", VARIABLE), I(0)),), I(1)))
    test("integer", p("is_integer", V("x")))
    test("float", p("is_float", V("x")))
    test("number", number)
    test("atom", constant)
    test("atomic", either(constant, number))
    test("compound", compound)
    test("callable", either(constant, compound))
    test("$is_character", is_kind(V("x"), CHAR))
    test("$is_list", Switch(V("x"), ((code.tag(".", 2), call("$is_list/1", Field(V("x"), 1))), (
        code.atom_key("[]"), I(1))), I(0)))
    code.define("ground/1", ("x",), call("ground", V("x"), I(0)))
    code.define("ground", ("x", "pending"), let("x", call("deref", V("x")), Switch(V("x"), ((
        ("tag", VARIABLE), I(0)),), If(call("compound/1", V("x")), call("ground_fields", V("x"), If(
            p("is_array", V("x")), I(1), I(0)), V("pending")), call("ground_rest", V("pending"))))))
    code.define("ground_rest", ("pending",), If(p("is_integer", V("pending")), I(1), call(
        "ground_fields", Field(V("pending"), 0), Field(V("pending"), 1), Field(V("pending"), 2))))
    size = If(p("is_array", V("x")), p("length", V("x")), p("field_count", V("x")))
    code.define("ground_fields", ("x", "i", "pending"), let("next", p("add", V("i"), I(1)), call(
        "ground", p("field_at", V("x"), V("i")), If(p("equal", V("next"), size), V("pending"), Make(
            CELL, (V("x"), V("next"), V("pending")))))))
    order = call("compare", V("a"), V("b"))
    for name, condition in (("==", "equal"), ("\\==", "not_equal"), ("@<", "less"), ("@=<", "less_equal"),
                            ("@>", "greater"), ("@>=", "greater_equal")):
        code.define(f"{name}/2", ("a", "b"), p(condition, order, I(0)))
    code.define("\\=/2", ("a", "b"), call("differ", V("a"), V("b")))
    code.define("$can_be_list/3", ("list", "name", "arity"), let("end", call("list_end", V("list")), Switch(V("end"), (
        (("tag", VARIABLE), I(1)), (code.atom_key("[]"), I(1))), call(
            "type_error", code.atom("list"), V("list"), call("deref", V("name")), call("deref", V("arity"))))))


def values(code):
    call = code.call

    def value(name, parameters, body):
        """The parameters are dereferenced."""
        for item in reversed(parameters):
            body = let(item, call("deref", V(item)), body)
        code.define(f"{name}/{len(parameters) + 1}", parameters, body)

    value("$name", ("t",), call("name", V("t")))
    value("$arity", ("t",), call("arity", V("t")))
    value("$compound", ("name", "n"), let("t", call("compound", V("name"), V("n")), do(
        call("fill", V("t"), If(p("is_array", V("t")), I(1), I(0)), If(
            p("is_array", V("t")), p("length", V("t")), p("field_count", V("t")))), V("t"))))
    code.define("fill", ("t", "i", "n"), If(p("less", V("i"), V("n")), do(
        p("assign_field", V("t"), V("i"), call("variable")), call("fill", V("t"), p("add", V("i"), I(1)), V("n"))),
        I(0)))
    # The index is from 1 to the arity.
    value("$argument", ("n", "t"), p("field_at", V("t"), If(p("is_array", V("t")), V("n"), p(
        "subtract", V("n"), I(1)))))
    value("$compare", ("a", "b"), switch(call("compare", V("a"), V("b")), (
        (("int", -1), code.atom("<")), (("int", 0), code.atom("="))), code.atom(">")))
    value("$copy", ("t",), call("copy", V("t")))
    value("$serial", ("v",), call("serial_of", V("v")))
    # The text of an atom or an integer.
    code.define("text_of", ("a",), If(p("is_integer", V("a")), call("integer_text", V("a")), call(
        "atom_text", V("a"))))
    for name, codes in (("$text_chars", 0), ("$text_codes", 1)):
        value(name, ("a",), let("text", call("text_of", V("a")), call("literal", V("text"), I(codes))))
    code.define("literal", ("text", "codes"), call(
        "text_list", V("text"), p("length", V("text")), V("codes"), code.atom("[]")))
    value("$atom_length", ("a",), call("text_length", call("text_of", V("a")), I(0), I(0)))
    value("$atom_of", ("list",), call("intern", call("list_text", V("list"))))
    value("$code_of", ("a",), p("special_payload", V("a")))
    value("$character_of", ("n",), p("special_%d" % CHAR, V("n")))
    value("$join", ("a", "b"), call("intern", call("concatenated", call("text_of", V("a")), call("text_of", V("b")))))
    code.define("concatenated", ("a", "b"), let("n", p("length", V("a")), let("m", p("length", V("b")), let(
        "text", p("new_text", p("add", V("n"), V("m"))), do(
            p("copy_text", V("text"), I(0), V("a"), I(0), V("n")),
            p("copy_text", V("text"), V("n"), V("b"), I(0), V("m")), V("text"))))))
    # Characters from `start` on, `count` of them.
    value("$part", ("a", "start", "count"), let("text", call("text_of", V("a")), let(
        "from", call("skip", V("text"), I(0), V("start")), let("to", call(
            "skip", V("text"), V("from"), V("count")), let(
            "n", p("subtract", V("to"), V("from")), let("part", p("new_text", V("n")), do(
                p("copy_text", V("part"), I(0), V("text"), V("from"), V("n")), call("intern", V("part")))))))))
    code.define("skip", ("text", "i", "count"), If(p("equal", V("count"), I(0)), V("i"), call(
        "skip", V("text"), p("add", V("i"), call("width", call("character_at", V("text"), V("i")))),
        p("subtract", V("count"), I(1)))))
    code.define("$operators/1", (), get(OPERATORS))
    value("$float_parts", ("f",), call("float_parts", V("f"), I(0)))
    # A positive float as integer * 2 ^ exponent, where the integer has 53 bits when the exponent allows that.
    code.define("float_parts", ("f", "e"), If(p("float_less_equal", Float(2.0 ** 53), V("f")), call(
        "float_parts", p("float_multiply", V("f"), Float(0.5)), p("add", V("e"), I(1))), If(
            both(p("float_less", V("f"), Float(2.0 ** 52)), p("less", I(-1074), V("e"))), call(
                "float_parts", p("float_multiply", V("f"), Float(2.0)), p("subtract", V("e"), I(1))),
            code.make("*", p("integer_of_float", V("f")), V("e")))))
    value("$counter", ("n",), Make(CELL, (V("n"),)))
    value("$increment", ("c",), let("n", p("add", Field(V("c"), 0), I(1)), do(
        p("assign_field", V("c"), I(0), V("n")), V("n"))))
    value("$counted", ("c",), Field(V("c"), 0))
    value("$set_operators", ("list",), do(put(OPERATORS, V("list")), V("list")))


def output(code):
    call = code.call

    def test(name, body):
        code.define(f"{name}/1", ("x",), let("x", call("deref", V("x")), body))

    text = call("text_of", V("x"))
    test("$put", call("put_text", text))
    test("$put_token", call("put_token", text))
    test("$put_codes", call("put_token", call("list_text", V("x"))))
    test("$put_quoted", call("put_token", call("quoted_text", text)))
    code.define("nl/0", (), call("put_text", Text(b"\n")))
    # The spaces between tokens are only decided inside one term.
    code.define("$start_term/0", (), do(put(LAST, I(0)), put(PREFIX, I(0)), I(1)))
    code.define("$to_errors/0", (), do(call("flush"), put(DESCRIPTOR, I(2)), I(1)))
    code.define("$after_prefix/0", (), do(put(PREFIX, I(1)), I(1)))
    code.define("$prefix_was_last/0", (), get(PREFIX))
    # After a letter or a quote a bracket would begin the arguments of a functor.
    code.define("$needs_space/0", (), either(call("letter", get(LAST)), p("equal", get(LAST), I(39))))
    code.define("$stop_reading/0", (), do(call("flush"), stop("pcc: a float with so many digits cannot be read\n")))
    test("$halt", do(call("flush"), p("exit", p("bit_and", V("x"), I(255)))))


def lists(code):
    call = code.call
    cell = code.tag(".", 2)
    code.define("list_end", ("list",), let("list", call("deref", V("list")), Switch(V("list"), (
        (cell, call("list_end", Field(V("list"), 1))),), V("list"))))
    code.define("$list_end/2", ("list",), call("list_end", V("list")))
    code.define("cells", ("list", "n"), let("list", call("deref", V("list")), Switch(V("list"), (
        (cell, call("cells", Field(V("list"), 1), p("add", V("n"), I(1)))),), V("n"))))
    code.define("$list_size/2", ("list",), call("cells", V("list"), I(0)))
    # findall/3 collects copies in a cell, the newest first.
    code.define("$collector/1", (), Make(CELL, (code.atom("[]"),)))
    code.define("$collect/2", ("collector", "t"), let("collector", call("deref", V("collector")), do(
        p("assign_field", V("collector"), I(0), code.make(".", call("copy", V("t")), Field(V("collector"), 0))), I(1))))
    code.define("$collected/2", ("collector",), call(
        "reversed", Field(call("deref", V("collector")), 0), code.atom("[]")))
    code.define("reversed", ("list", "tail"), Switch(V("list"), ((cell, call(
        "reversed", Field(V("list"), 1), code.make(".", Field(V("list"), 0), V("tail")))),), V("tail")))
    add_sorting(code, cell)
    # The variables of a term from left to right, each once: a found one is bound to a mark until the end.
    code.define("$variables/2", ("t",), let("trail", get(TRAIL), let("mark", get(MARK), do(
        put(MARK, get(SERIAL)), let("found", call("collect_variables", V("t"), I(0), code.atom("[]")), do(
            call("undo", get(TRAIL), V("trail")), put(MARK, V("mark")), call(
                "reversed", V("found"), code.atom("[]"))))))))
    code.define("collect_variables", ("t", "pending", "found"), let("t", call("deref", V("t")), Switch(V("t"), ((
        ("tag", VARIABLE), do(call("bind", V("t"), I(0)), call(
            "variables_rest", V("pending"), code.make(".", V("t"), V("found"))))),), If(
                call("compound/1", V("t")), call("variables_fields", V("t"), If(
                    p("is_array", V("t")), I(1), I(0)), V("pending"), V("found")),
                call("variables_rest", V("pending"), V("found"))))))
    code.define("variables_rest", ("pending", "found"), If(p("is_integer", V("pending")), V("found"), call(
        "variables_fields", Field(V("pending"), 0), Field(V("pending"), 1), Field(V("pending"), 2), V("found"))))
    size = If(p("is_array", V("t")), p("length", V("t")), p("field_count", V("t")))
    code.define("variables_fields", ("t", "i", "pending", "found"), let("next", p("add", V("i"), I(1)), call(
        "collect_variables", p("field_at", V("t"), V("i")), If(p("equal", V("next"), size), V("pending"), Make(
            CELL, (V("t"), V("next"), V("pending")))), V("found"))))


def add_sorting(code, cell):
    """A stable merge sort of a proper list. Mode 0 keeps equal elements, 1 drops them, 2 compares the keys."""
    call = code.call
    code.define("$sort/3", ("list", "mode"), let("mode", call("deref", V("mode")), let(
        "n", call("cells", V("list"), I(0)), If(p("equal", V("n"), I(0)), code.atom("[]"), Field(call(
            "sort_part", call("deref", V("list")), V("n"), V("mode")), 0)))))
    # Gives a cell with the sorted elements and the rest of the list.
    code.define("sort_part", ("list", "n", "mode"), If(p("equal", V("n"), I(1)), Make(CELL, (
        code.make(".", call("deref", Field(V("list"), 0)), code.atom("[]")), call("deref", Field(V("list"), 1)))), let(
            "half", p("shift_right", V("n"), I(1)), let("left", call("sort_part", V("list"), V("half"), V("mode")), let(
                "right", call("sort_part", Field(V("left"), 1), p("subtract", V("n"), V("half")), V("mode")), Make(
                    CELL, (call("merge", Field(V("left"), 0), Field(V("right"), 0), V("mode"), code.atom("[]")),
                           Field(V("right"), 1))))))))
    push = lambda source: code.make(".", Field(V(source), 0), V("result"))
    step = lambda left, right, result: call("merge", left, right, V("mode"), result)
    after_a, after_b = Field(V("a"), 1), Field(V("b"), 1)
    chosen = let("order", call("sort_order", Field(V("a"), 0), Field(V("b"), 0), V("mode")), If(
        p("greater", V("order"), I(0)), step(V("a"), after_b, push("b")), If(
            both(p("equal", V("order"), I(0)), p("equal", V("mode"), I(1))),
            step(V("a"), after_b, V("result")), step(after_a, V("b"), push("a")))))
    # The result is built from its end, so it is turned around at last.
    second = Switch(V("b"), ((cell, chosen),), call("reversed", V("result"), V("a")))
    code.define("merge", ("a", "b", "mode", "result"), Switch(
        V("a"), ((cell, second),), call("reversed", V("result"), V("b"))))
    code.define("sort_order", ("a", "b", "mode"), If(p("equal", V("mode"), I(2)), call(
        "compare", Field(V("a"), 0), Field(V("b"), 0)), call("compare", V("a"), V("b"))))


def entries(code):
    call = code.call
    code.define("throw/1", ("ball", "k"), let("ball", call("deref", V("ball")), Switch(V("ball"), ((
        ("tag", VARIABLE), do(call("instantiation_error", code.atom("throw"), I(1)), call("throw_waiting"))),),
        call("throw", V("ball")))))
    context = code.make("/", V("name"), V("arity"))

    def error(name, parameters, term):
        code.define(name, (*parameters, "name", "arity"), call("raise", code.make("error", term, context)))

    error("type_error", ("kind", "culprit"), code.make("type_error", V("kind"), V("culprit")))
    error("instantiation_error", (), code.atom("instantiation_error"))
    error("evaluation_error", ("kind",), code.make("evaluation_error", V("kind")))
    unknown = code.make("/", V("name"), V("arity"))
    code.define("unknown_procedure", ("name", "arity"), call("throw", code.make("error", code.make(
        "existence_error", code.atom("procedure"), unknown), unknown)))
    fields = [I(0)] * STATE_SIZE
    fields[BUFFER] = p("new_text", I(CAPACITY))
    fields[DESCRIPTOR] = I(1)
    fields[OPERATORS] = operators(code)
    fields[DECLARED] = call("declared")
    # The first choice point ends the chain and is never tried.
    fields[CHOICES] = Make(CHOICE, (I(0),) * 5)
    code.definitions["state"] = Make(STATE, tuple(fields))
    code.define("finish", (), do(call("flush"), If(get(PROBLEMS), Stop(b"", 1), I(0))))


def operators(code):
    """The first table of operators as a list."""
    table = code.atom("[]")
    for priority, kind, names in reversed(INITIAL_OPERATORS):
        fixity = code.atom("infix" if kind in INFIX_TYPES else "prefix")
        for name in reversed(names.split()):
            entry = code.make("op", fixity, code.atom(name), I(priority), code.atom(kind))
            table = code.make(".", entry, table)
    return table
