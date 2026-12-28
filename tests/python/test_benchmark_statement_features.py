"""Independent host answers for the statements and expressions workloads."""

import pytest

from benchmarks.python.features import expressions, statements


# Each entry gives the contribution of iteration i, independently of the
# control flow, parameter binding or exception mechanism being exercised.
STATEMENTS = {
    "core.control.if-elif": lambda i: (i + 1, 2 * i + 3, i - 2, 5 - i)[i % 4],
    "core.control.for-else": lambda i: (i, i + 1, i + 2, 2 * i + 1)[i % 4],
    "core.control.while-else": lambda i: (2, 3, 4, i)[i % 4],
    "core.control.continue": lambda i: (0, i + 1, i + 1)[i % 3],
    "core.control.match-or": lambda i: (i + 2, 3, i + 2, i - 1)[i % 4],
    "core.control.implicit-return": lambda i: (3, i + 1)[i % 2],
    "core.scope.global": lambda i: 2 * (i + 1),
    "core.scope.nonlocal": lambda i: 3 * (i + 1) // 2,
    "core.scope.delete-local": lambda i: (i + 1, 5)[i % 2],
    "core.call.positional-only": lambda i: i + 3,
    "core.call.defaults": lambda i: 3 * i + 1,
    "core.call.keyword-only": lambda i: 2 * i + 5,
    "core.call.varargs": lambda i: i + 8,
    "core.call.varkw": lambda i: i + 6,
    "core.call.binding-error": lambda i: i + 1,
    "core.call.recursion": lambda i: sum(map(int, str(i)[-3:])),
    "core.closure.escaped-cell": lambda i: i + 1,
    "core.closure.lambda-default": lambda i: 2 * i + 1,
    "core.call.decorated": lambda i: 2 * i + 2,
    "core.exception.else": lambda i: (3, 42, 21, 14)[i % 4],
    "core.exception.reraise": lambda i: i + 1,
    "core.exception.explicit-cause": lambda i: i + 2,
    "core.exception.return-finally": lambda i: i + 2,
    "core.exception.assertion": lambda i: (i + 2, 1)[i % 2],
}

EXPRESSIONS = {
    "core.expression.conditional": lambda i: (-i, i + 2, i + 2)[i % 3],
    "core.expression.boolean-operands": lambda i: (7, i + 1, i + 1)[i % 3],
    "core.expression.short-circuit": lambda i: (0, 12, 6, 4)[i % 4],
    "core.expression.not": lambda i: (1, 0, 0, 0)[i % 4],
    "core.expression.chained-comparison": lambda i: (0, 1, 1, 1, 0, 0)[i % 6],
    "core.expression.walrus": lambda i: (7, 7, 2, 3, 4)[i % 5],
    "core.expression.identity": lambda i: (0, 1, 1, 1)[i % 4],
    "core.expression.not-in": lambda i: (0, 1, 1, 0, 0)[i % 5],
    "core.expression.unary": lambda i: i + 1,
    "core.expression.bitwise": lambda i: (13, 12, 15, 14, 9, 8, 11, 10)[i % 8],
    "core.expression.signed-shifts": lambda i: i - (i + 3) // 4,
    "core.expression.power": lambda i: (0, 1, 8, 27, 64, 125, 216)[i % 7],
    "core.expression.true-division": lambda i: 0.5 * (i + 1),
    "core.expression.floor-division": lambda i: -((i + 4) // 5),
    "core.expression.modulo": lambda i: (0, -4, -3, -2, -1)[i % 5],
    "core.assignment.chained": lambda i: 2 * i + 2,
    "core.assignment.parallel": lambda i: (5, 2)[i % 2],
    "core.assignment.nested": lambda i: i + 12,
    "core.expression.list-unpacking": lambda i: i + 12,
    "core.comprehension.nested-filter": lambda i: 2 * i + 4,
    "core.expression.repr-format": lambda i: max(2, len(str(i))),
}


@pytest.mark.parametrize("group, answers", [(statements, STATEMENTS), (expressions, EXPRESSIONS)],
                         ids=["statements", "expressions"])
def test_registered_operations_have_independent_answers(group, answers):
    assert group.CASES.keys() == answers.keys()
    for name, (operation, warmup) in group.CASES.items():
        contribution = answers[name]
        for count in (0, 1, 7, 63, 64, 65, 4 * 64, 16 * 64, 64):
            expected = int(sum(contribution(i) for i in range(count)))
            answer = operation(count)
            assert type(answer) is int and answer == expected, (name, count, answer, expected)
            if count == 64:
                assert warmup == expected, name


def test_global_case_restores_the_callers_value(monkeypatch):
    monkeypatch.setattr(statements, "_counter", 109)
    assert statements.global_state(4) == 20
    assert statements._counter == 109
