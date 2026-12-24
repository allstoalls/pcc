"""The control constructs: functions of (compiler, goal, barrier, rest, environment, mode).

`rest` is what follows the goal, and `mode` tells what a failure continues with.
"""
from pcc.frontends.source_tree import Node
from pcc.ir.functional import Lambda, Let, Var

from .clauses import FAILING, Goals, LeaveHandler, Mode
from .code import HANDLERS, do, get
from .goals import atom, compound, conjunction, internal, is_body, is_control


def control_true(compiler, goal, barrier, rest, environment, mode):
    return rest.emit(compiler, environment, mode)


def control_fail(compiler, goal, barrier, rest, environment, mode):
    return compiler.failed(mode)


def control_cut(compiler, goal, barrier, rest, environment, mode):
    following = rest.emit(compiler, environment, Mode(None, True))
    return following if mode.clean else do(compiler.code.call("cut", environment.value(barrier)), following)


def control_conjunction(compiler, goal, barrier, rest, environment, mode):
    return Goals(compiler, conjunction(goal), barrier, rest).emit(compiler, environment, mode)


def control_or(compiler, goal, barrier, rest, environment, mode):
    first, second = goal.children
    if is_control(first, "->", 2):
        return compiler.branches(*first.children, second, barrier, rest, environment, mode)
    return compiler.branches(None, first, second, barrier, rest, environment, mode)


def control_then(compiler, goal, barrier, rest, environment, mode):
    return compiler.branches(*goal.children, None, barrier, rest, environment, mode)


def control_not(compiler, goal, barrier, rest, environment, mode):
    inner, position = goal.children[0], goal.position
    if not is_body(inner):
        inner = compound("call", position, inner)
    return compiler.branches(inner, atom("fail", position), atom("true", position), barrier, rest, environment, mode)


def control_once(compiler, goal, barrier, rest, environment, mode):
    inner, position = goal.children[0], goal.position
    if not is_body(inner):
        inner = compound("call", position, inner)
    return compiler.branches(inner, atom("true", position), None, barrier, rest, environment, mode)


def control_call(compiler, goal, barrier, rest, environment, mode):
    inner = goal.children[0]
    if inner.kind == "var" or not is_body(inner):
        return compiler.program.goal(compiler, goal, rest, environment, mode)

    def opaque(mode):
        return compiler.with_barrier(environment, lambda key, after: Goals(
            compiler, conjunction(inner), key, rest).emit(compiler, after, Mode(None, mode.clean)))
    return compiler.settled(mode, opaque)


def control_unify(compiler, goal, barrier, rest, environment, mode):
    left, right = goal.children
    if right.kind == "var" and (left.kind != "var" or not environment.has(right.value)):
        left, right = right, left
    if left.kind != "var":
        if left.kind == right.kind == "compound" and (left.value, len(left.children)) == (
                right.value, len(right.children)):
            position = goal.position
            goals = [compound("=", position, *pair) for pair in zip(left.children, right.children)]
            return Goals(compiler, goals, barrier, rest).emit(compiler, environment, mode)
        return compiler.build(left, environment, lambda term, after: named(compiler, term, lambda name: compiler.match(
            right, name, after, mode, lambda inner, then: rest.emit(compiler, inner, then))))
    if left.value in compiler.voids:
        return rest.emit(compiler, environment, mode)
    if environment.has(left.value):
        return compiler.match(right, environment.value(left.value).name, environment, mode, lambda after, then:
                              rest.emit(compiler, after, then))
    if left.value in compiler.names_of(right):
        # The variable occurs in its own value.
        return compiler.initialized((left.value,), environment, lambda after: compiler.match(
            right, after.value(left.value).name, after, mode, lambda inner, then: rest.emit(compiler, inner, then)))
    return compiler.build(right, environment, lambda term, after: named(compiler, term, lambda name: rest.emit(
        compiler, after.bind(left.value, name), mode)))


def named(compiler, term, use):
    if isinstance(term, Var):
        return use(term.name)
    name = compiler.fresh("t")
    return Let(name, term, use(name))


def control_is(compiler, goal, barrier, rest, environment, mode):
    target, expression = goal.children
    return compiler.expressions.value(expression, environment, lambda name, _: compiler.match(
        target, name, environment, mode, lambda after, then: rest.emit(compiler, after, then)))


def control_catch(compiler, goal, barrier, rest, environment, mode):
    inner, catcher, recovery = goal.children
    if not is_body(inner) or not is_body(recovery):
        return compiler.program.goal(compiler, goal, rest, environment, mode)
    # The catcher and the recovery see the variables of the goal as they were before it ran.
    shared = compiler.names_of(catcher) | compiler.names_of(recovery) | (compiler.names_of(inner) & rest.names)
    outer, choice = compiler.fresh("#outer"), compiler.fresh("#choice")

    def protected(environment):
        after = compiler.point(rest, environment)
        recover = Lambda((), compiler.with_barrier(environment, lambda key, inner: Goals(
            compiler, conjunction(recovery), key, after).emit(compiler, inner, FAILING)), "recover")
        names = compiler.fresh("outer"), compiler.fresh("choice")
        running = environment.bind(outer, names[0]).bind(choice, names[1])
        code = compiler.code
        return Let(names[0], get(HANDLERS), compiler.build(catcher, running, lambda term, inside: Let(
            names[1], code.call("handle", term, recover), Goals(compiler, conjunction(inner), choice, LeaveHandler(
                choice, outer, after)).emit(compiler, inside, FAILING))))
    return compiler.settled(mode, lambda _: compiler.initialized(shared, environment, protected))


def expanded(expand):
    """A control construct that is short for another goal."""
    def control(compiler, goal, barrier, rest, environment, mode):
        return compiler.goal(expand(compiler, environment, goal), barrier, rest, environment, mode)
    return control


def findall_goal(compiler, environment, goal):
    position = goal.position
    template, inner, result = goal.children
    collector = Node("var", position, compiler.fresh("#collector"))
    goals = [internal("$collector", position, collector)]
    if result.kind != "var" or environment.has(result.value):
        goals.append(internal("$can_be_list", position, result, atom("findall", position), Node(
            "integer", position, 3)))
    collect = compound(",", position, internal("$collect", position, collector, template), atom("fail", position))
    goals.append(compound(";", position, compound(",", position, compound("call", position, inner), collect),
                          internal("$collected", position, collector, result)))
    while len(goals) > 1:
        goals[-2:] = [compound(",", position, *goals[-2:])]
    return goals[0]


CONTROL = {
    ("true", 0): control_true, ("fail", 0): control_fail, ("false", 0): control_fail, ("!", 0): control_cut,
    (",", 2): control_conjunction, (";", 2): control_or, ("->", 2): control_then, ("\\+", 1): control_not,
    ("once", 1): control_once, ("call", 1): control_call, ("=", 2): control_unify, ("is", 2): control_is,
    ("catch", 3): control_catch, ("findall", 3): expanded(findall_goal),
}
