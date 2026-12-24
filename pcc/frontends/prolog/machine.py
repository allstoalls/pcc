"""The Prolog machine as functions of the functional layer.

A predicate takes its arguments and a success continuation, and every call is a
tail call. Nothing waits on the native stack: a choice point is an object that
holds the function to continue with, the choice point before it, and the trail
and the serial number of the newest variable at its time. So failure, cut and
an error only change the state and then call a continuation. A loop that a cut
makes deterministic runs in constant memory, and choice points are limited by
memory instead of the stack.

A variable is trailed only when it is older than the newest choice point.
"""
from pcc.ir.functional import Call, Field, Global, If, Int, Lambda, Make, Switch, Var

from .code import (
    BALL, CELL, CHOICE, CHOICES, COPIED, FIRST_FUNCTOR, HANDLER, HANDLERS, MARK, PENDING, PROBLEMS, SERIAL,
    START, THROWN, TRAIL, TRAILED, UNBOUND, VARIABLE, both, do, either, get, is_kind, is_object, let,
    negate, p, put, signal, switch,
)

V, I = Var, Int
# Fields of a choice point, of a trail entry, and of a handler.
RETRY, OLDER, TRAIL_THEN, SERIAL_THEN, HANDLERS_THEN = range(5)
VARIABLE_THEN, WORD_THEN, NEXT = range(3)
CATCHER, RECOVERY, BARRIER, OUTER = range(4)


def closure(body):
    return Lambda((), body, "continuation")


def variables(code):
    call = code.call
    content = Field(V("v"), 0)
    code.define("deref", ("v",), Switch(V("v"), ((("tag", VARIABLE), let("content", content, If(
        is_kind(V("content"), UNBOUND), V("v"), call("deref", V("content"))))),), V("v")))
    code.define("variable", (), let("state", Global("state"), let(
        "serial", p("add", Field(V("state"), SERIAL), I(1)), do(
            p("assign_field", V("state"), I(SERIAL), V("serial")),
            Make(VARIABLE, (p("special_%d" % UNBOUND, V("serial")),))))))
    # The variable must be unbound, and the value dereferenced.
    code.define("bind", ("v", "value"), let("old", content, do(
        If(p("less_equal", p("special_payload", V("old")), get(MARK)),
           put(TRAIL, Make(TRAILED, (V("v"), V("old"), get(TRAIL)))), I(0)),
        p("assign_field", V("v"), I(0), V("value")))))
    code.define("serial_of", ("v",), p("special_payload", content))


def choices(code):
    call = code.call
    code.define("push", ("retry",), let("state", Global("state"), let("serial", Field(V("state"), SERIAL), do(
        p("assign_field", V("state"), I(CHOICES), Make(CHOICE, (
            V("retry"), Field(V("state"), CHOICES), Field(V("state"), TRAIL), V("serial"),
            Field(V("state"), HANDLERS)))),
        p("assign_field", V("state"), I(MARK), V("serial"))))))
    code.define("undo", ("entry", "end"), If(
        p("identical", V("entry"), V("end")), put(TRAIL, V("end")), do(
            p("assign_field", Field(V("entry"), VARIABLE_THEN), I(0), Field(V("entry"), WORD_THEN)),
            call("undo", Field(V("entry"), NEXT), V("end")))))
    code.define("fail", (), let("choice", get(CHOICES), let("older", Field(V("choice"), OLDER), do(
        call("undo", get(TRAIL), Field(V("choice"), TRAIL_THEN)),
        call("back_to", V("older")),
        put(HANDLERS, Field(V("choice"), HANDLERS_THEN)),
        Call(Field(V("choice"), RETRY), ())))))
    code.define("back_to", ("choice",), do(put(MARK, Field(V("choice"), SERIAL_THEN)), put(CHOICES, V("choice"))))
    # A cut also drops the trail entries of variables that are newer than the choice point that remains.
    code.define("cut", ("barrier",), let("top", get(CHOICES), If(
        p("identical", V("top"), V("barrier")), I(0), do(
            call("tidy", get(TRAIL), Field(call("oldest_above", V("top"), V("barrier")), TRAIL_THEN),
                 Field(V("barrier"), SERIAL_THEN)),
            call("back_to", V("barrier"))))))
    code.define("oldest_above", ("choice", "barrier"), let("older", Field(V("choice"), OLDER), If(
        p("identical", V("older"), V("barrier")), V("choice"), call("oldest_above", V("older"), V("barrier")))))
    code.define("tidy", ("entry", "end", "serial"), put(TRAIL, call(
        "kept", V("entry"), V("end"), V("serial"), V("end"))))
    code.define("kept", ("entry", "end", "serial", "result"), If(
        p("identical", V("entry"), V("end")), V("result"), let("next", Field(V("entry"), NEXT), call(
            "kept", V("next"), V("end"), V("serial"), If(
                p("less_equal", p("special_payload", Field(V("entry"), WORD_THEN)), V("serial")),
                Make(TRAILED, (Field(V("entry"), VARIABLE_THEN), Field(V("entry"), WORD_THEN), V("result"))),
                V("result"))))))


def size_of(name):
    """The fields to compare and the index of the first one, as terms, for an object in a variable."""
    return If(p("is_array", V(name)), p("length", V(name)), p("field_count", V(name)))


def unification(code):
    call = code.call
    pending = Make(PENDING, (V("a"), V("b"), p("add", V("i"), I(1)), V("pending")))
    code.define("unify", ("a", "b"), call("unify_with", V("a"), V("b"), I(0)))
    code.define("unify_with", ("a", "b", "pending"), let("a", call("deref", V("a")), let(
        "b", call("deref", V("b")), If(
            p("same_word", V("a"), V("b")), call("unify_rest", V("pending")),
            Switch(V("a"), ((("tag", VARIABLE), Switch(V("b"), ((("tag", VARIABLE), If(
                p("identical", V("a"), V("b")), call("unify_rest", V("pending")), do(
                    # The younger variable points to the older one, which may live longer.
                    If(p("less", call("serial_of", V("a")), call("serial_of", V("b"))),
                       call("bind", V("b"), V("a")), call("bind", V("a"), V("b"))),
                    call("unify_rest", V("pending"))))),), do(
                        call("bind", V("a"), V("b")), call("unify_rest", V("pending"))))),),
                Switch(V("b"), ((("tag", VARIABLE), do(
                    call("bind", V("b"), V("a")), call("unify_rest", V("pending")))),),
                    If(both(is_object("a"), is_object("b")), call("unify_objects", V("a"), V("b"), V("pending")),
                       I(0))))))))
    code.define("unify_rest", ("pending",), If(p("is_integer", V("pending")), I(1), call(
        "unify_fields", Field(V("pending"), 0), Field(V("pending"), 1), Field(V("pending"), 2),
        Field(V("pending"), 3))))
    code.define("unify_objects", ("a", "b", "pending"), let("tag", p("tag", V("a")), If(
        p("not_equal", V("tag"), p("tag", V("b"))), I(0), If(
            p("identical", V("a"), V("b")), call("unify_rest", V("pending")), If(
                p("greater_equal", V("tag"), I(FIRST_FUNCTOR)),
                call("unify_fields", V("a"), V("b"), I(0), V("pending")), If(
                    p("is_float", V("a")),
                    If(p("float_equal", V("a"), V("b")), call("unify_rest", V("pending")), I(0)),
                    If(p("equal", p("length", V("a")), p("length", V("b"))),
                       call("unify_fields", V("a"), V("b"), I(0), V("pending")), I(0))))))))
    code.define("unify_fields", ("a", "b", "i", "pending"), let("x", p("field_at", V("a"), V("i")), let(
        "y", p("field_at", V("b"), V("i")), call("unify_with", V("x"), V("y"), If(
            p("equal", p("add", V("i"), I(1)), size_of("a")), V("pending"), pending)))))
    # Whether two terms do not unify. Every binding is undone.
    code.define("differ", ("a", "b"), let("mark", get(MARK), let("trail", get(TRAIL), do(
        put(MARK, get(SERIAL)), let("same", call("unify", V("a"), V("b")), do(
            call("undo", get(TRAIL), V("trail")), put(MARK, V("mark")), negate(V("same"))))))))


VAR_CLASS, FLOAT_CLASS, INTEGER_CLASS, ATOM_CLASS, COMPOUND_CLASS = range(5)


def comparison(code):
    """The standard order: variables by age, floats, integers, atoms, then compounds by arity, name, arguments."""
    call = code.call
    order = If(p("less", V("a"), V("b")), I(-1), If(p("equal", V("a"), V("b")), I(0), I(1)))
    code.define("order", ("a", "b"), order)
    code.define("class", ("v",), If(p("is_integer", V("v")), I(INTEGER_CLASS), If(
        p("not_equal", p("special_kind", V("v")), I(-1)), I(ATOM_CLASS), Switch(V("v"), (
            (("tag", VARIABLE), I(VAR_CLASS)),), If(p("is_float", V("v")), I(FLOAT_CLASS), I(COMPOUND_CLASS))))))
    code.define("compare", ("a", "b"), call("compare_with", V("a"), V("b"), I(0)))
    code.define("compare_with", ("a", "b", "pending"), let("a", call("deref", V("a")), let(
        "b", call("deref", V("b")), If(p("same_word", V("a"), V("b")), call("compare_rest", V("pending")), let(
            "class", call("class", V("a")), let("other", call("class", V("b")), If(
                p("not_equal", V("class"), V("other")), call("order", V("class"), V("other")), switch(V("class"), (
                    (("int", VAR_CLASS), call("compare_next", call(
                        "order", call("serial_of", V("a")), call("serial_of", V("b"))), V("pending"))),
                    (("int", FLOAT_CLASS), call("compare_next", call("order_floats", V("a"), V("b")), V("pending"))),
                    (("int", INTEGER_CLASS), call("order", V("a"), V("b"))),
                    (("int", ATOM_CLASS), call("order_atoms", V("a"), V("b")))),
                    call("compare_objects", V("a"), V("b"), V("pending"))))))))))
    code.define("order_floats", ("a", "b"), If(p("float_less", V("a"), V("b")), I(-1), If(
        p("float_equal", V("a"), V("b")), I(0), I(1))))
    code.define("compare_next", ("result", "pending"), If(
        p("equal", V("result"), I(0)), call("compare_rest", V("pending")), V("result")))
    code.define("compare_rest", ("pending",), If(p("is_integer", V("pending")), I(0), call(
        "compare_fields", Field(V("pending"), 0), Field(V("pending"), 1), Field(V("pending"), 2),
        Field(V("pending"), 3))))
    arrays = either(p("is_array", V("a")), p("is_array", V("b")))
    code.define("compare_objects", ("a", "b", "pending"), If(
        p("identical", V("a"), V("b")), call("compare_rest", V("pending")), If(
            both(p("equal", p("tag", V("a")), p("tag", V("b"))), negate(arrays)),
            call("compare_arguments", V("a"), V("b"), I(1), V("pending")), let(
                "arity", call("arity", V("a")), let("other", call("arity", V("b")), If(
                    p("not_equal", V("arity"), V("other")), call("order", V("arity"), V("other")), let(
                        "result", call("order_atoms", call("name", V("a")), call("name", V("b"))), If(
                            p("not_equal", V("result"), I(0)), V("result"),
                            call("compare_arguments", V("a"), V("b"), I(1), V("pending"))))))))))
    # The arguments of two terms with the same functor have the same indices.
    code.define("compare_arguments", ("a", "b", "i", "pending"), let("i", If(
        p("is_array", V("a")), V("i"), p("subtract", V("i"), I(1))), call(
            "compare_fields", V("a"), V("b"), V("i"), V("pending"))))
    code.define("compare_fields", ("a", "b", "i", "pending"), let("x", p("field_at", V("a"), V("i")), let(
        "y", p("field_at", V("b"), V("i")), call("compare_with", V("x"), V("y"), If(
            p("equal", p("add", V("i"), I(1)), size_of("a")), V("pending"),
            Make(PENDING, (V("a"), V("b"), p("add", V("i"), I(1)), V("pending"))))))))
    code.define("same", ("a", "b"), p("equal", call("compare", V("a"), V("b")), I(0)))


def copies(code):
    """copy_term: a variable of the source points to its copy until the end."""
    call = code.call
    code.define("copy", ("t",), let("root", Make(CELL, (I(0),)), do(
        put(COPIED, I(0)), put(START, get(SERIAL)), call("copy_into", V("t"), V("root"), I(0), I(0)),
        call("copied", get(COPIED)), put(COPIED, I(0)), Field(V("root"), 0))))
    code.define("copied", ("entry",), If(p("is_integer", V("entry")), I(0), do(
        p("assign_field", Field(V("entry"), VARIABLE_THEN), I(0), Field(V("entry"), WORD_THEN)),
        call("copied", Field(V("entry"), NEXT)))))
    place = p("assign_field", V("target"), V("i"), V("t"))
    code.define("copy_into", ("t", "target", "i", "pending"), let("t", call("deref", V("t")), switch(V("t"), (
        (("tag", VARIABLE), let("word", Field(V("t"), 0), do(
            If(p("greater", p("special_payload", V("word")), get(START)), place, let(
                "new", call("variable"), do(
                    put(COPIED, Make(TRAILED, (V("t"), V("word"), get(COPIED)))),
                    p("assign_field", V("t"), I(0), V("new")),
                    p("assign_field", V("target"), V("i"), V("new"))))),
            call("copy_rest", V("pending"))))),
    ), If(either(p("is_integer", V("t")), either(p("not_equal", p("special_kind", V("t")), I(-1)),
                                                p("is_float", V("t")))),
          do(place, call("copy_rest", V("pending"))), let("new", call("blank", V("t")), do(
              p("assign_field", V("target"), V("i"), V("new")), call(
                  "copy_fields", V("t"), V("new"), If(p("is_array", V("t")), I(1), I(0)), V("pending"))))))))
    code.define("copy_rest", ("pending",), If(p("is_integer", V("pending")), I(0), call(
        "copy_fields", Field(V("pending"), 0), Field(V("pending"), 1), Field(V("pending"), 2),
        Field(V("pending"), 3))))
    code.define("copy_fields", ("t", "target", "i", "pending"), let("next", p("add", V("i"), I(1)), call(
        "copy_into", p("field_at", V("t"), V("i")), V("target"), V("i"), If(
            p("equal", V("next"), size_of("t")), V("pending"),
            Make(PENDING, (V("t"), V("target"), V("next"), V("pending")))))))


def errors(code):
    call = code.call
    # An error waits in the state while a builtin returns the signal to its caller.
    code.define("raise", ("ball",), do(put(BALL, V("ball")), signal(THROWN)))
    code.define("throw", ("ball",), call("rethrow", call("copy", V("ball"))))
    code.define("rethrow", ("ball",), let("handler", get(HANDLERS), If(
        p("is_integer", V("handler")), call("uncaught", V("ball")), let(
            "choice", Field(V("handler"), BARRIER), do(
                call("undo", get(TRAIL), Field(V("choice"), TRAIL_THEN)),
                call("back_to", Field(V("choice"), OLDER)), put(HANDLERS, Field(V("handler"), OUTER)), If(
                    call("unify", V("ball"), Field(V("handler"), CATCHER)),
                    Call(Field(V("handler"), RECOVERY), ()),
                    call("rethrow", V("ball"))))))))
    code.define("throw_waiting", (), let("ball", get(BALL), do(put(BALL, I(0)), call("throw", V("ball")))))
    # catch/3. The handler works while its goal runs. A choice point remembers the handlers of its time.
    code.define("handle", ("catcher", "recovery"), do(call("push", closure(call("fail"))), let(
        "choice", get(CHOICES), do(put(HANDLERS, Make(HANDLER, (
            V("catcher"), V("recovery"), V("choice"), get(HANDLERS)))), V("choice")))))
    code.define("leave_handler", ("choice", "outer"), do(put(HANDLERS, V("outer")), If(
        p("identical", get(CHOICES), V("choice")), call("back_to", Field(V("choice"), OLDER)), I(0))))


def directives(code):
    """Run a goal of the file once. A failure is reported and remembered, and the program goes on."""
    call = code.call
    code.define("directive", ("goal", "report"), let("bottom", get(CHOICES), do(
        call("push", closure(I(0))), let("result", Call(V("goal"), (closure(I(1)),)), do(
            put(CHOICES, V("bottom")), put(MARK, I(0)), put(TRAIL, I(0)), put(HANDLERS, I(0)),
            If(V("result"), I(0), do(call("flush"), p("write_error", V("report")), put(PROBLEMS, I(1)))))))))


def add_machine(code):
    for part in (variables, choices, unification, comparison, copies, errors, directives):
        part(code)
