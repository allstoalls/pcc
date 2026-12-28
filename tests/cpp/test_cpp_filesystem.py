"""C++17 [fs.class.path], [fs.path.gen], [fs.op.funcs] on the owned POSIX headers."""
import pytest

from pcc.frontends.c.codegen.c_codegen import postprocess_ir_text
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import TARGET, UNAVAILABLE, run_owned_cpp
from tests.cpp.owned_execution import unit_ir
from tests.owned_ir_validation import verify_ir_text


PROGRAM = r"""
#include <filesystem>
#include <fstream>
#include <algorithm>
#include <vector>
namespace fs = std::filesystem;

int cpp_test_entry() {
    fs::path dir = "tree";
    fs::path child = dir / std::string_view("sub");
    fs::path file = child / "entry.txt";
    if (file.parent_path() != child || file.filename() != "entry.txt") return 1;
    if ((dir / "/other") != "/other" || (dir / "").string() != "tree/") return 2;
    if (file.lexically_relative(dir).string() != "sub/entry.txt") return 3;
    if (dir.lexically_relative(child) != ".." || dir.lexically_relative(dir) != ".") return 4;
    if (!dir.lexically_relative("/tree").empty() || fs::path("/").parent_path() != "/") return 5;
    if (fs::path("a//b") != "a/b" || !(fs::path("a/b") < fs::path("a-"))) return 6;
    std::vector<fs::path> paths;
    paths.push_back(file);
    paths.push_back(dir);
    std::sort(paths.begin(), paths.end());
    if (paths[0] != dir || paths[1] != file) return 7;
    std::error_code ec;
    if (fs::is_regular_file(file, ec) || !ec) return 8;
    if (!fs::create_directories(child, ec) || ec || !fs::is_directory(child, ec)) return 9;
    if (fs::create_directories(child) || fs::is_regular_file(child)) return 10;
    { std::ofstream old(file, std::ios::binary); old << "old"; }
    if (!fs::is_regular_file(file, ec) || ec || fs::create_directory(file, ec) || !ec) return 11;
    fs::path tmp = file.string() + ".tmp";
    std::ofstream(tmp, std::ios::binary) << "updated";
    fs::rename(tmp, file, ec);
    if (ec || fs::is_regular_file(tmp)) return 12;
    fs::rename(tmp, file, ec);
    if (!ec || !fs::is_regular_file(file, ec) || ec) return 13;
    std::ifstream input(file, std::ios::binary);
    return input.get() == 'u' ? 42 : 14;
}
"""


def _source(program, target, mode):
    return preprocess_cpp(program, source_name="files.cpp", cpp_args=["-std=" + mode], target_triple=target)


@pytest.mark.parametrize("target, mode", [(TARGET, "c++23"), ("x86_64-unknown-linux-gnu", "c++17")])
def test_file_operations_lower_to_target_ir(target, mode):
    text = postprocess_ir_text(unit_ir(_source(PROGRAM, target, mode), target))
    verify_ir_text(text)
    for name in ("stat", "mkdir", "rename", "fopen"):
        assert "@" + name + "(" in text


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_posix_filesystem_program(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert run_owned_cpp([("files.cpp", _source(PROGRAM, TARGET, "c++23"))], tmp_path, monkeypatch) == 42
    assert (tmp_path / "tree/sub/entry.txt").read_bytes() == b"updated"
    assert not (tmp_path / "tree/sub/entry.txt.tmp").exists()
