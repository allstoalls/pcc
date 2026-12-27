// Runs the tests of one file: runner [name part]. One line for each, then the counts.
#include <gtest/gtest.h>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <sys/wait.h>
#include <unistd.h>

namespace testing {
namespace internal {

State& state() {
  static State* made = new State();
  return *made;
}

void Reporter::operator=(const Message& message) const {
  State& now = state();
  if (kind_ == Kind::skip) {
    now.skipped = true;
    return;
  }
  ++now.failures;
  const char* name = std::strrchr(file_, '/');
  std::cout << "  " << (name ? name + 1 : file_) << ":" << line_ << ": " << text_ << " " << message.str() << "\n";
}

bool dies(const std::function<void()>& statement, const char* text) {
  std::cout.flush();
  int ends[2];
  if (pipe(ends) != 0) return false;
  pid_t child = fork();
  if (child == 0) {
    dup2(ends[1], 2);
    close(ends[0]);
    close(ends[1]);
    statement();
    _exit(0);
  }
  close(ends[1]);
  std::string said;
  char block[512];
  for (;;) {
    ssize_t count = read(ends[0], block, sizeof block);
    if (count <= 0) break;
    said.append(block, static_cast<std::size_t>(count));
  }
  close(ends[0]);
  int status = 0;
  waitpid(child, &status, 0);
  return status != 0 && said.find(text) != std::string::npos;
}

}  // namespace internal
}  // namespace testing

int main(int argc, char** argv) {
  using namespace testing::internal;
  State& now = state();
  int passed = 0, failed = 0, skipped = 0;
  for (std::size_t i = 0; i < now.cases.size(); ++i) {
    Case& one = now.cases[i];
    std::string name = one.suite + "." + one.name;
    if (argc > 1 && name.find(argv[1]) == std::string::npos) continue;
    now.failures = 0;
    now.skipped = false;
    std::cout << "run " << name << std::endl;
    try {
      std::unique_ptr<testing::Test> test(one.make());
      test->SetUp();
      if (!now.skipped) test->TestBody();
      test->TearDown();
    } catch (const std::exception& error) {
      ++now.failures;
      std::cout << "  exception " << error.what() << "\n";
    } catch (...) {
      ++now.failures;
      std::cout << "  exception\n";
    }
    if (now.failures) ++failed;
    else if (now.skipped) ++skipped;
    else ++passed;
    std::cout << (now.failures ? "FAILED " : now.skipped ? "skipped " : "ok ") << name << std::endl;
  }
  std::cout << passed << " passed, " << failed << " failed, " << skipped << " skipped" << std::endl;
  return failed != 0;
}
