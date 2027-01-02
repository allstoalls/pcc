// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Checker {
void SharedFile::offer(Slice<Task> more) {
    mu.lock();
    tasks.push_all(more);
    task_count = len(tasks);
    mu.unlock();
}

SharedFile::Task SharedFile::take(bool is_helper) {
    mu.lock();
    Task task{};
    while (!task.node && len(tasks))
        if (auto last = tasks[--tasks.n]; claim(last.node)) task = last;
    task_count = len(tasks);
    if (is_helper && task.node) taken.push(task);
    mu.unlock();
    return task;
}

}
