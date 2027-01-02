"""A Prolog file to a module that runs its directives.

Every predicate of the file is compiled, so that a goal that is not supported
is found even where nothing calls it. Predicates of the library are taken when
a goal needs them.
"""
from pcc.ir.functional import Global, Int, Program, Text, Var, compile_program
from pcc.frontends.source_tree import Node, SourceError

from . import parse_source
from .arithmetic import add_arithmetic, add_evaluation
from .builtins import BUILTINS, add_builtins
from .calls import add_calls
from .clauses import COMPARISON_KEYS, ClauseCompiler, Environment
from .code import Code, let, p
from .control import CONTROL
from .library import BUILTIN_MODULE, LIBRARIES
from .machine import add_machine, closure
from .modules import Module, Predicate
from .selection import Selection
from .texts import add_characters, add_lists, add_names, add_output, add_quotes, add_tables
from .unsupported import UNSUPPORTED

V, I = Var, Int
SPELLED = {f"library({name})": text for name, text in LIBRARIES.items()}  # For the operators that they export.

CHANGING = frozenset(("assertz", "asserta", "retract", "retractall", "clause"))
# The arguments of control constructs that are goals.
GOALS_WITHIN = {(",", 2): (0, 1), (";", 2): (0, 1), ("->", 2): (0, 1), ("\\+", 1): (0,), ("once", 1): (0,),
                ("call", 1): (0,), ("catch", 3): (0, 2), ("findall", 3): (1,)}


def compile_source(text, filename, target):
    """The IR module of a Prolog file, with `void run(i32)` as its entry."""
    return compile_program(ProgramCompiler(text, filename, target).program(), target)


def mentions(tree, names):
    """Whether an atom or a functor of the file has one of the names."""
    pending = [tree]
    while pending:
        node = pending.pop()
        if node.value in names and node.kind in ("atom", "compound"):
            return True
        pending.extend(node.children)
    return False


class ProgramCompiler:
    def __init__(self, text, filename, target):
        self.code = Code(target)
        for part in (add_machine, add_arithmetic, add_characters, add_output, add_quotes, add_lists, add_names,
                     add_builtins):
            part(self.code)
        self.clauses = ClauseCompiler(self, CONTROL)
        self.libraries = {}
        self.needed = []       # Predicates that are not compiled yet.
        self.calls = set()     # The N of every call/N that the program uses.
        self.filename = filename
        self.names = None
        self.builtins = None
        self.builtins = self.library(BUILTIN_MODULE)
        tree = parse_source(text, filename, SPELLED)
        self.user = Module("user", tree, False, self)
        # Whether clauses can change while the program runs.
        self.changes = mentions(tree, CHANGING) or any(item.dynamic for item in self.user.predicates.values())

    # Names ---------------------------------------------------------------------

    def library(self, name):
        """The module of a library file, or None."""
        if name not in self.libraries:
            if name not in LIBRARIES:
                return None
            # The entry comes first, because library files import each other.
            tree = parse_source(LIBRARIES[name], f"library({name})", SPELLED)
            self.libraries[name] = Module(name, tree, True, self)
        return self.libraries[name]

    def protected(self):
        """Builtins that a file cannot define."""
        if self.names is None:
            self.names = set(self.exported(self.builtins)) - {("print", 1)}
            self.names |= {key for key in (*BUILTINS, *CONTROL, *COMPARISON_KEYS) if not key[0].startswith("$")}
        return self.names

    @staticmethod
    def exported(module):
        return [key for item in module.exports for key in module.indicator_of(item)]

    def builtin(self, key, internal):
        found = self.builtins.predicates.get(key)
        if found is None:
            found = BUILTINS.get(key)
        if found is not None and (internal or key in self.protected() or key == ("print", 1)):
            return found
        return None

    def module(self, node):
        """The module that qualifies a goal."""
        found = self.user if node.value == "user" else self.library(node.value)
        if found is None:
            raise SourceError(node.position, f"the module {node.value} is not available",
                              code="prolog.unsupported.module")
        return found

    # Goals ---------------------------------------------------------------------

    def goal(self, compiler, goal, rest, environment, mode):
        """A goal that is no control construct of the clause compiler."""
        key = goal.value, len(goal.children)
        found = compiler.module.lookup(key)
        if found is None and not compiler.module.library:
            self.refuse_unsupported(goal)
        if found is None and self.changes:
            return compiler.settled(mode, lambda _: compiler.build(
                goal, environment, lambda term, after: self.code.call(
                    "call_added", term, rest.closure(compiler, after))))
        if found is None:
            return self.code.call("unknown_procedure", self.code.atom(key[0]), I(key[1]))
        if isinstance(found, Predicate):
            return compiler.call_predicate(self.require(found), goal.children, rest, environment, mode)
        if found.kind == "call":
            if found.name == "call":
                self.calls.add(found.arity)
            return compiler.call_predicate(found.function, goal.children, rest, environment, mode)
        if found.kind == "test":
            def tested(terms, after):
                term = self.code.call(found.function, *terms)
                if found.signals:
                    return compiler.outcome(term, mode, lambda name: compiler.test(
                        V(name), mode, rest.emit(compiler, after, mode)))
                return compiler.test(term, mode, rest.emit(compiler, after, mode))
            return compiler.build_all(goal.children, environment, tested)

        def valued(terms, after):
            term = self.code.call(found.function, *terms)

            def matched(name):
                return compiler.match(goal.children[-1], name, after, mode, lambda inner, then: rest.emit(
                    compiler, inner, then))
            if found.signals:
                return compiler.outcome(term, mode, matched)
            name = compiler.fresh("r")
            return let(name, term, matched(name))
        return compiler.build_all(goal.children[:-1], environment, valued)

    def require(self, predicate):
        """The function of a predicate, which will be compiled."""
        if predicate.function is None:
            predicate.function = f"{predicate.module.name}:{predicate.name}/{predicate.arity}"
            self.needed.append(predicate)
        return predicate.function

    # The program -----------------------------------------------------------------

    def program(self):
        code, user = self.code, self.user
        dynamic = [predicate for predicate in user.predicates.values() if predicate.dynamic]
        steps = [code.call("declare", I(index), code.atom(predicate.name), I(predicate.arity))
                 for index, predicate in enumerate(dynamic)]
        # What happens while the file is read, in its order, then what waits for the end.
        events = [(clause.order, 0, clause, index) for index, predicate in enumerate(dynamic)
                  for clause in predicate.clauses]
        events += [(directive.order, 1, directive, number) for number, directive in enumerate(user.directives)
                   if not directive.last]
        events.sort(key=lambda event: (event[0], event[1], event[3]))
        for _, kind, item, index in events:
            steps.append(self.run_directive(item) if kind else self.load_clause(dynamic[index], item, index))
        steps += [self.run_directive(directive) for directive in user.directives if directive.last]
        for predicate in user.predicates.values():
            self.require(predicate)  # Even one that nothing calls must be free of unsupported goals.
            for clause in predicate.clauses:
                self.check_goals(clause.goals)
        self.require_uncaught()
        self.compile_needed()
        if self.changes:
            self.calls.add(1)
        if self.calls:
            add_calls(self)
        add_evaluation(code)
        add_tables(code)
        code.define("declared", (), p("new_array", I(max(len(dynamic), 1)), I(0)))
        state = code.definitions.pop("state")
        functions = list(code.definitions.items())
        return Program((*functions, ("state", state), *((None, step) for step in steps), (None, code.call("finish"))))

    def run_directive(self, directive):
        if not directive.last:
            self.check_order(directive)
        position = directive.goal.position
        predicate = Predicate(self.user, f"directive at {position.line}:{position.column}", 0)
        predicate.clauses.append(self.user.numbered([], [directive.goal], position))
        what = "the initialization goal" if directive.last else "the goal of the directive"
        return self.code.call("directive", Global(self.require(predicate)), Text(
            f"{position}: {what} failed\n".encode("utf-8")))

    def load_clause(self, predicate, clause, index):
        """The step that adds a clause of the file to a dynamic predicate."""
        position, compiler = clause.position, self.clauses
        head = Node("compound", position, predicate.name, clause.arguments) if clause.arguments else Node(
            "atom", position, predicate.name)
        body = clause.goals[-1] if clause.goals else Node("atom", position, "true")
        for goal in clause.goals[-2::-1]:
            body = Node("compound", position, ",", (goal, body))
        compiler.voids = clause.voids
        name = compiler.fresh(f"clause of {predicate.name}/{predicate.arity}")
        self.code.define(name, (), compiler.build(
            Node("compound", position, ":-", (head, body)), Environment({}), lambda term, _: self.code.call(
                "load_clause", I(index), term)))
        return self.code.call(name)

    def check_goals(self, goals):
        """Find what is not supported, also where the compiler sees that nothing gets there."""
        pending = list(goals)
        while pending:
            goal = pending.pop()
            key = goal.value, len(goal.children)
            if key in GOALS_WITHIN:
                pending.extend(goal.children[index] for index in GOALS_WITHIN[key])
            elif goal.kind in ("atom", "compound") and self.user.lookup(key) is None and key not in CONTROL:
                self.refuse_unsupported(goal)

    def refuse_unsupported(self, goal):
        """Raise the diagnostic of a goal that has a meaning which is not compiled."""
        name, arity = goal.value, len(goal.children)
        if (name, arity) in UNSUPPORTED:
            raise SourceError(goal.position, f"{name}/{arity} is not available", code=UNSUPPORTED[name, arity])
        if name.startswith("$"):
            raise SourceError(goal.position, f"{name}/{arity} is an internal predicate of another system",
                              code="prolog.unsupported.internal-predicate")

    def define_dynamic(self, predicate):
        """Calls of a dynamic predicate go to its clauses in the database."""
        names = [f"a{index}" for index in range(predicate.arity)]
        goal = self.code.make(predicate.name, *map(Var, names)) if names else self.code.atom(predicate.name)
        index = [item for item in self.user.predicates.values() if item.dynamic].index(predicate)
        self.code.define(predicate.function, (*names, "k"), self.code.call("call_declared", I(index), goal, Var("k")))

    def require_uncaught(self):
        reporter = self.require(self.builtins.predicates["$uncaught", 1])
        self.code.define("uncaught", ("ball",), self.code.call(reporter, V("ball"), closure(I(0))))

    def compile_needed(self):
        while self.needed or self.clauses.waiting:
            self.clauses.finish()
            if self.needed:
                predicate = self.needed.pop()
                if predicate.dynamic:
                    self.define_dynamic(predicate)
                else:
                    Selection(self, predicate).define()

    def check_order(self, directive):
        """A directive runs while the file is read, so it cannot use clauses that follow it."""
        by_name = {}
        for predicate in self.user.predicates.values():
            by_name.setdefault(predicate.name, []).append(predicate)
        seen, pending = set(), [directive.goal]
        while pending:
            node = pending.pop()
            pending.extend(node.children)
            if node.kind not in ("atom", "compound"):
                continue
            for predicate in by_name.get(node.value, ()):
                # A term with fewer arguments can still become a goal of call/N.
                if predicate in seen or predicate.arity < len(node.children):
                    continue
                seen.add(predicate)
                for clause in predicate.clauses:
                    if clause.order > directive.order and predicate.dynamic:
                        break  # The database does not have this clause yet.
                    if clause.order > directive.order:
                        raise SourceError(directive.goal.position, f"this directive uses {predicate.name}/"
                                          f"{predicate.arity}, which has clauses after it; initialization/1 waits "
                                          "for the end of the file",
                                          code="prolog.unsupported.directive-before-definition")
                    pending.extend(clause.goals)
