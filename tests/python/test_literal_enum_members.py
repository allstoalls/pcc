"""Python Library Reference, EnumType iteration, aliases and member lookup."""

from pathlib import Path
import subprocess
import sys

import pytest

from pcc.frontends.python.py_ast import ClassDef
from pcc.frontends.python.py_lift import parse_and_lift
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime


PROGRAM = '''
from enum import Enum as Plain, auto as next_value
import enum as kinds

class Strategy(Plain):
    FIRST = next_value()
    SAME = 1
    LATER = 9
    SECOND = 3
    AFTER = next_value()

class Other(kinds.Enum):
    FIRST = 1

class Kind(str, kinds.Enum):
    DEAD = "dead"
    AGAIN = "dead"
    OTHER = "other"

def choose(flag):
    if flag:
        return Strategy.AFTER
    return Strategy.SAME

def count(cls):
    table = {key: 0 for key in cls}
    for item in cls:
        table[item] += 1
        print(item.name, item.value, table[item], cls[item.name] is item,
              type(item) is cls, cls(item.value) is item, cls(item) is item)
    print(len(cls), len(table))

count(Strategy)
count(Kind)
print(choose(False).name, choose(True).name.lower())
print(Strategy.FIRST is Strategy.SAME, Strategy.FIRST == Other.FIRST, Strategy.FIRST == 1)
print(Strategy.SAME in Strategy, 9 in Strategy, Other.FIRST in Strategy)
print(Strategy["SAME"] is Strategy.FIRST, Kind["AGAIN"] is Kind.DEAD)
print(Kind.DEAD == "dead", str(Kind.DEAD), repr(Kind.DEAD), len(Kind.DEAD))
print({Kind.DEAD: 42}["dead"], hash(Strategy.SECOND) == hash("SECOND"))
print(format(Kind.DEAD), format(Kind.DEAD, ">12"), f"{Kind.OTHER:<12}|", "{:^20}|".format(Strategy.SECOND))
print(format(Strategy.SECOND, "s"), Other.FIRST.__format__(">14"))
try:
    Strategy(4)
except ValueError as error:
    print(str(error))
'''


@pytest.mark.parametrize("source", [
    "from enum import Enum\nEnum = object\nclass P(Enum): x = 1",
    "from enum import Enum, auto\nauto = compute\nclass P(Enum): x = auto()",
    "import enum as en\nclass P(en.Enum): x = compute()",
    "from enum import Enum\nclass P(Enum):\n    x = 3\n    def __new__(cls, v): pass",
    "from enum import Enum\nclass P(float, Enum): x = 1",
    "from enum import Enum\nclass P(str, Enum): x = 3",
    "from enum import Enum\nclass P(Enum):\n    _generate_next_value_ = f\n    x = 2",
    "from enum import Enum, auto\nclass P(Enum):\n    auto = 3\n    x = auto()",
    "from enum import Enum, auto\nclass P(Enum):\n    def _generate_next_value_(*args): return 9\n    x = auto()",
])
def test_other_declarations_are_not_expanded(source):
    module = parse_and_lift(source + "\n", "probe.py", "probe")
    assert isinstance(module.body[-1], ClassDef) and module.body[-1].name == "P"
    assert not any(isinstance(item, ClassDef) and item.name.startswith("_pcc_literal_enum_type")
                   for item in module.body)


@pytest.mark.parametrize("relative,name", [
    ("c/passes/context.py", "AllocStrategy"), ("c/ssa/loop_phi.py", "LoopPhiKind"),
])
def test_original_pass_enums_publish_members_and_a_metaclass(relative, name):
    path = Path(__file__).parents[2] / "pcc/frontends" / relative
    module = parse_and_lift(path.read_text(), str(path), "pcc.frontends." + relative[:-3].replace("/", "."))
    owner, = [item for item in module.body if isinstance(item, ClassDef) and item.name == name]
    keyword, meta = owner.keywords[0]
    assert keyword == "metaclass"
    assert any(isinstance(item, ClassDef) and item.name == meta.ident for item in module.body)


@pytest.mark.integration
@pytest.mark.parametrize("separate", (False, True), ids=["local", "imported"])
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_enum_identity_and_iteration(
    tmp_path, capfd, request, python_program_compiler, explicit_owned_runtime, separate,
):
    reference = subprocess.run([sys.executable, "-I", "-c", PROGRAM], capture_output=True,
                               text=True, check=True, timeout=10)
    assert not reference.stderr
    mode = request.node.callspec.params["python_program_compiler"]
    source = PROGRAM
    if separate:
        definitions, body = PROGRAM.split("def count(cls):")
        (tmp_path / "events.py").write_text(definitions)
        source = "from events import Strategy, Other, Kind, choose\n\ndef count(cls):" + body
    assert_owned_program(source, reference.stdout, tmp_path, python_program_compiler,
                         mode, explicit_owned_runtime, capfd, provenance_probe="2")
