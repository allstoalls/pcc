"""Libraries of packages, read from their `.cabal` files."""
from pathlib import Path

import pytest

from pcc.frontends.haskell.packages import read_package
from pcc.frontends.source_tree import SourceError

LIBRARIES = Path(__file__).parents[2] / "projects/ghc-9.14.2/libraries"
DESCRIPTION = """
cabal-version: 2.4
name:          sample
flag fast
  default: False
  manual:  True
common shared
  default-extensions: BangPatterns, MagicHash
  cpp-options: -DSHARED -DLEVEL=3
library
  import: shared
  default-language: Haskell2010
  exposed-modules: Data.A
                   Data.B   -- the second one
  hs-source-dirs: src
  include-dirs: include
  if os(windows)
    c-sources: cbits/windows.c
  elif arch(aarch64) && !flag(fast)
    c-sources: cbits/aarch64/find.c
    cc-options: -O2 -DSMALL
  else
    c-sources: cbits/find.c
  if impl(ghc >= 9.4) && (os(linux) || os(osx))
    other-modules: Data.C
  if impl(ghc < 9) || impl(ghc ==8.10.*)
    other-modules: Data.Old
test-suite tests
  c-sources: cbits/test.c
"""


@pytest.fixture
def described(tmp_path):
    def read(text=DESCRIPTION, **options):
        for name, content in {
                "sample.cabal": text, "src/Data/A.hs": "module Data.A where", "src/Data/B.lhs": "> module Data.B where",
                "src/Data/C.hs": "module Data.C where", "src/Data/Old.hs": "", "include/sizes.h": "#define SIZE 8",
                "cbits/find.c": "", "cbits/aarch64/find.c": "", "cbits/windows.c": ""}.items():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_text(content)
        return read_package(tmp_path / "sample.cabal", **options)
    return read


def test_conditions_choose_the_fields_of_one_target(described):
    package = described(system="darwin", machine="arm64")
    assert (package.name, sorted(package.modules)) == ("sample", ["Data.A", "Data.B", "Data.C"])
    assert [path.name for path in package.c_sources] == ["find.c"] and package.c_options == ["-DSMALL"]
    assert package.c_sources[0].parent.name == "aarch64"
    assert described(system="linux", machine="x86_64").c_sources[0].parent.name == "cbits"
    assert described(machine="arm64", flags={"Fast": True}).c_options == []
    assert sorted(described(system="windows").modules) == ["Data.A", "Data.B"]
    assert described(system="windows").c_sources[0].name == "windows.c"


def test_a_module_is_read_as_the_package_says(described):
    text, name, options = described().sources()["Data.B"]
    assert (text, name, options.language) == ("> module Data.B where", "B.lhs", "Haskell2010")
    assert options.extensions == ("BangPatterns", "MagicHash") and options.definitions == {"SHARED": "1", "LEVEL": "3"}
    assert options.headers.get("sizes.h") == "#define SIZE 8" and options.headers.get("other.h") is None
    assert "SIZEOF_HSWORD" in options.headers.get("MachDeps.h")


def test_c_code_for_the_vectors_of_one_machine_gives_way_to_the_common_file(described):
    files, options = described(machine="arm64").c_code()
    assert [path.relative_to(path.parents[1]).as_posix() for path in files] == ["cbits/find.c"]
    assert options["cpp_args"] == ["-DSMALL"] and options["include_dirs"][0].endswith("include")


@pytest.mark.parametrize("old, new, message", [
    ("os(windows)", "os windows", "17:3: this condition is not understood"),
    ("import: shared", "import: missing", "the common part missing is missing"),
    ("\nlibrary\n", "\nexecutable x\n", "the package has no library"),
    ("  include-dirs: include", "  include", "expected a field or a condition"),
])
def test_a_wrong_description_is_refused(described, old, new, message):
    with pytest.raises(SourceError) as caught:
        described(DESCRIPTION.replace(old, new))
    assert message in str(caught.value)


@pytest.mark.parametrize("name, modules, c_files", [
    ("containers/containers/containers", 38, 0), ("transformers/transformers", 24, 0), ("mtl/mtl", 24, 0),
    ("bytestring/bytestring", 31, 5), ("binary/binary", 9, 0), ("text/text", 54, 4)])
def test_packages_of_ghc(name, modules, c_files):
    package = read_package(LIBRARIES / (name + ".cabal"), "linux", "x86_64", {"simdutf": False})
    assert (len(package.modules), len(package.c_sources)) == (modules, c_files)
