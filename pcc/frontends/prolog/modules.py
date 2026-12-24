"""Files as modules: clauses, declarations, directives in order, and which predicate a name means."""
from dataclasses import dataclass, field

from pcc.frontends.source_tree import Node, SourceError

from .goals import conjunction, is_control
from .unsupported import UNSUPPORTED
from .grammar import translated
from .reader import file_specification

# Declarations that say nothing about what a program does.
SILENT = frozenset((("meta_predicate", 1), ("non_counted_backtracking", 1)))


@dataclass(eq=False)
class Clause:
    arguments: list
    goals: list
    voids: frozenset
    position: object
    order: int = 0  # Its number in the file.


@dataclass(eq=False)
class Predicate:
    module: object
    name: str
    arity: int
    clauses: list = field(default_factory=list)
    dynamic: bool = False
    position: object = None
    function: str = None  # Set once the program needs it.


@dataclass(eq=False)
class Directive:
    goal: Node
    order: int  # The number of clauses before it.
    last: bool = False  # initialization/1 waits for the end of the file.


def indicators(node):
    """The Name/Arity terms of a declaration: one, a list or a conjunction."""
    result, pending = [], [node]
    while pending:
        item = pending.pop()
        if item.kind == "list" and item.value is None or is_control(item, ",", 2):
            pending.extend(reversed(item.children))
        elif is_control(item, "/", 2) and item.children[0].kind == "atom" and item.children[1].kind == "integer":
            result.append((item.children[0].value, item.children[1].value))
        elif item.kind != "atom" or item.value != "[]":
            raise SourceError(item.position, "a predicate indicator Name/Arity is expected here")
    return result


class Module:
    def __init__(self, name, tree, library, program):
        self.name, self.library, self.program = name, library, program
        self.predicates = {}   # (name, arity) -> Predicate
        self.imports = {}      # (name, arity) -> Predicate or Builtin
        self.exports = []
        self.directives = []
        self.operators = []    # (order, node) of op/3 directives
        self.discontiguous = set()
        self.count = 0         # Clauses read so far.
        self.anonymous = 0
        self.last = None
        for item in tree.children:
            self.item(item)

    def item(self, item):
        if item.kind == "directive":
            self.directive(item.children[0])
        elif item.kind == "fact":
            self.clause(item.children[0], None)
        elif item.kind == "rule":
            self.clause(*item.children)
        elif item.kind == "grammar_rule":
            self.clause(*translated(self, *item.children))
        # A query, its answers and the text after end_of_file do nothing when Scryer loads a file.

    # Clauses -------------------------------------------------------------------

    def clause(self, head, body):
        if head.kind not in ("atom", "compound"):
            if head.kind == "list":
                raise SourceError(head.position, "a clause for a list; is this consult/1?",
                                  code="prolog.unsupported.consult")
            raise SourceError(head.position, "the head of a clause must be an atom or a compound term")
        if is_control(head, ":", 2):
            raise SourceError(head.position, "a clause for another module",
                              code="prolog.unsupported.qualified-clause")
        key = head.value, len(head.children)
        if not self.library and key in self.program.protected():
            raise SourceError(head.position, f"{key[0]}/{key[1]} is a builtin predicate and cannot be redefined")
        predicate = self.predicate(*key, head.position)
        if self.last is not predicate and predicate.clauses and key not in self.discontiguous:
            raise SourceError(head.position, f"the clauses of {key[0]}/{key[1]} are not together, "
                                             "and no discontiguous/1 declaration allows it")
        self.last = predicate
        self.count += 1
        predicate.clauses.append(self.numbered(head.children, [] if body is None else conjunction(body),
                                               head.position))

    def state(self, position):
        """A variable for the list between two parts of a grammar body."""
        self.anonymous += 1
        return Node("var", position, f"S#{self.anonymous}")

    def dynamic(self, name, arity, position):
        predicate = self.predicate(name, arity, position)
        if (name, arity) in self.program.protected():
            raise SourceError(position, f"{name}/{arity} is a builtin predicate and cannot be dynamic")
        if predicate.clauses and not predicate.dynamic:
            raise SourceError(position, f"{name}/{arity} has clauses before this declaration",
                              code="prolog.unsupported.late-dynamic")
        predicate.dynamic = True

    def predicate(self, name, arity, position):
        if (name, arity) in (("term_expansion", 2), ("goal_expansion", 2)):
            raise SourceError(position, f"{name}/{arity} changes how the file is read",
                              code=UNSUPPORTED[name, arity])
        found = self.predicates.get((name, arity))
        if found is None:
            found = self.predicates[name, arity] = Predicate(self, name, arity, position=position)
        return found

    def numbered(self, arguments, goals, position):
        """A clause. Each `_` gets a name, and variables that occur once are found."""
        arguments, goals = list(arguments), list(goals)
        counts, pending = {}, [*arguments, *goals]
        while pending:
            node = pending.pop()
            if node.kind == "var":
                if node.value == "_":
                    self.anonymous += 1
                    node.value = f"_#{self.anonymous}"
                counts[node.value] = counts.get(node.value, 0) + 1
            pending.extend(node.children)
        while goals and is_control(goals[0], "=", 2) and self.moved(goals[0].children, arguments, counts):
            goals.pop(0)
        voids = frozenset(name for name, count in counts.items() if count == 1)
        return Clause(arguments, goals, voids, position, self.count)

    @staticmethod
    def moved(sides, arguments, counts):
        """Put a term that the first goal unifies with an argument into the head, where it selects the clause."""
        for variable, term in (sides, sides[::-1]):
            if variable.kind == "var" and counts[variable.value] == 2 and term.kind != "var":
                for index, argument in enumerate(arguments):
                    if argument.kind == "var" and argument.value == variable.value:
                        arguments[index] = term
                        del counts[variable.value]
                        return True
        return False

    # Directives ----------------------------------------------------------------

    def directive(self, goal):
        """A declaration, or a goal to run when the file has been read up to here."""
        key = (goal.value, len(goal.children)) if goal.kind in ("atom", "compound") else (None, 0)
        if key == ("module", 2):
            exports = goal.children[1]
            self.exports = [] if exports.kind == "atom" else [
                item for item in exports.children if not is_control(item, "op", 3)]
        elif key == ("use_module", 1):
            self.use(goal, None)
        elif key == ("use_module", 2):
            wanted = goal.children[1]
            self.use(goal, [] if wanted.kind == "atom" else [
                item for item in wanted.children if not is_control(item, "op", 3)])
        elif key == ("dynamic", 1):
            for name, arity in indicators(goal.children[0]):
                self.dynamic(name, arity, goal.position)
        elif key == ("discontiguous", 1):
            self.discontiguous.update(indicators(goal.children[0]))
        elif key in SILENT:
            pass
        elif key == ("initialization", 1):
            self.directives.append(Directive(goal.children[0], self.count, True))
        elif key == ("set_prolog_flag", 2) and self.reads_only(goal):
            pass
        elif key in UNSUPPORTED_DECLARATIONS:
            raise SourceError(goal.position, f"the declaration {key[0]}/{key[1]}", code=UNSUPPORTED_DECLARATIONS[key])
        else:
            self.directives.append(Directive(goal, self.count))

    @staticmethod
    def reads_only(goal):
        """The reader has applied this flag. A program cannot ask for it."""
        flag, value = goal.children
        if flag.kind == "atom" and flag.value == "occurs_check" and (value.kind, value.value) != ("atom", "false"):
            raise SourceError(goal.position, "unification with the occurs check",
                              code="prolog.unsupported.occurs-check-flag")
        return flag.kind == "atom" and flag.value in ("double_quotes", "occurs_check")

    def use(self, goal, wanted):
        specification = goal.children[0]
        if not is_control(specification, "library", 1):
            raise SourceError(goal.position, "the import of another file", code="prolog.unsupported.imported-file")
        name = file_specification(specification.children[0])
        found = self.program.library(name)
        if found is None:
            raise SourceError(goal.position, f"library({name}) is not available", code="prolog.unsupported.library")
        exported = {}
        for item in found.exports:
            exported.update(self.entry(found, item))
        if wanted is None:
            self.imports.update(exported)
            return
        for item in wanted:
            for key in self.indicator_of(item):
                if key not in exported:
                    raise SourceError(item.position, f"library({name}) does not export {key[0]}/{key[1]}",
                                      code=UNSUPPORTED.get(key))
                self.imports[key] = exported[key]

    @staticmethod
    def indicator_of(item):
        if is_control(item, "//", 2) and item.children[1].kind == "integer":
            return [(item.children[0].value, item.children[1].value + 2)]
        return indicators(item)

    def entry(self, module, item):
        return {key: module.lookup(key) for key in self.indicator_of(item)}

    # Names -----------------------------------------------------------------------

    def lookup(self, key):
        """What a name means here: an own predicate, an imported one, or a builtin."""
        found = self.predicates.get(key)
        if found is None:
            found = self.imports.get(key)
        return self.program.builtin(key, self.library) if found is None else found


UNSUPPORTED_DECLARATIONS = {
    ("table", 1): "prolog.unsupported.tabling",
    ("attribute", 1): "prolog.unsupported.attributed-variables",
    ("multifile", 1): "prolog.unsupported.multifile",
    ("include", 1): "prolog.unsupported.included-file",
    ("ensure_loaded", 1): "prolog.unsupported.imported-file",
}
