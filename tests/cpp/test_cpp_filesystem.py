"""C++17 [fs.class.path], [fs.path.gen], [fs.op.funcs], [fs.class.rec.dir.itr]."""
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


WALK_PROGRAM = r"""
#include <filesystem>
#include <algorithm>
#include <vector>
#include <unistd.h>
namespace fs = std::filesystem;
int cpp_test_entry() {
    const int before = dup(STDOUT_FILENO);
    if (before < 0 || close(before)) return 7;
    const fs::path src("tree");
    std::vector<fs::path> files;
    int entries = 0;
    for (const auto& entry : fs::recursive_directory_iterator(src)) {
        if (++entries > 6) return 1;
        if (entry.is_regular_file() && !entry.path().filename().string().contains(".extracted"))
            files.push_back(entry.path().lexically_relative(src));
    }
    std::sort(files.begin(), files.end());
    if (entries != 6 || files.size() != 2 || files[0] != "a" || files[1] != "sub/b") return 2;
    std::error_code error;
    auto end = fs::recursive_directory_iterator();
    if (fs::recursive_directory_iterator("missing", error) != end || !error) return 3;
    if (fs::recursive_directory_iterator(src / "empty", error) != end || error) return 4;
    int count = 0;
    for (auto it = fs::recursive_directory_iterator(src, error); !error && it != end; it.increment(error)) {
        if (!it->is_regular_file(error)) continue;
        if (it->path().filename().string() != ".extracted") ++count;
    }
    if (error || count != 2) return 5;
    {
        auto first = fs::recursive_directory_iterator(src);
        auto other = first;
        if (other != first || (*other).path() != first->path()) return 6;
        const fs::path saved = first->path();
        if ((*first++).path() != saved || first->path() == saved) return 8;
    }
    for (const auto &entry : fs::recursive_directory_iterator(src)) {
        if (entry.path().filename() == "b") break;
    }
    const int after = dup(STDOUT_FILENO);
    if (after != before || close(after)) return 9;
    return 42;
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
@pytest.mark.pcc_source_group(legacy="cpp-darwin-native", name="cpp-darwin-owned")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_posix_filesystem_program(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert run_owned_cpp([("files.cpp", _source(PROGRAM, TARGET, "c++23"))], tmp_path, monkeypatch) == 42
    assert (tmp_path / "tree/sub/entry.txt").read_bytes() == b"updated"
    assert not (tmp_path / "tree/sub/entry.txt.tmp").exists()


@pytest.mark.parametrize("target", [TARGET, "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"])
def test_recursive_walk_lowers_to_target_ir(target):
    text = postprocess_ir_text(unit_ir(_source(WALK_PROGRAM, target, "c++23"), target))
    verify_ir_text(text)
    for name in ("opendir", "readdir", "closedir", "lstat", "stat"):
        assert "@" + name + "(" in text


@pytest.mark.xdist_group(name="cpp-darwin-native")
@pytest.mark.pcc_source_group(legacy="cpp-darwin-native", name="cpp-darwin-owned")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_recursive_walk_program(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "tree"
    (root / "sub").mkdir(parents=True)
    (root / "empty").mkdir()
    (root / "a").touch()
    (root / "sub/b").touch()
    (root / "sub/.extracted").touch()
    (root / "sub/loop").symlink_to("..", target_is_directory=True)
    assert run_owned_cpp([("walk.cpp", _source(WALK_PROGRAM, TARGET, "c++23"))], tmp_path, monkeypatch) == 42
