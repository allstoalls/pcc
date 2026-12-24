"""TaskGroup semantics, separately from native coroutine lowering."""
from __future__ import annotations

import importlib
import contextvars
import gc
import sys
import threading
import time

import pytest


@pytest.fixture
def model(monkeypatch):
    """The package on CPython, with Python in place of the runtime calls."""
    monkeypatch.setitem(sys.modules, "_pcc_async", importlib.import_module("pcc.stdlib._pcc_async"))
    module = importlib.import_module("pcc.stdlib.asyncio")
    selector_events = importlib.import_module("pcc.stdlib.asyncio.selector_events")

    def resume(coroutine, value, error):
        return coroutine.throw(error) if error is not None else coroutine.send(value)

    monkeypatch.setattr(module.tasks, "_resume_native", resume)
    for user in (module.events, module.base_events, sys.modules["_pcc_async"]):
        monkeypatch.setattr(user, "_thread_key", threading.get_ident)
    # Without a notifier the loop polls its files.
    monkeypatch.setattr(selector_events, "_io_open", lambda: 0)
    monkeypatch.setattr(selector_events, "_idle_wait", lambda delay_ns: time.sleep(delay_ns / 1000000000))
    yield module
    left = [reference() for reference in module.tasks._scheduled_tasks.values()]
    assert [task for task in left if task is not None and not task.done()] == []
    assert module.tasks._current_tasks == {}


def test_group_overlaps_waits_and_keeps_dynamic_results(model):
    seen = []
    async def child(value):
        seen.append(("start", value))
        await model.sleep(0.01)
        assert len([entry for entry in seen if entry[0] == "start"]) == 3
        return value * 2
    async def main():
        function = {"child": child}["child"]
        async with model.TaskGroup() as group:
            tasks = [group.create_task(function(value)) for value in range(3)]
        return [task.result() for task in tasks]
    assert model.run(main()) == [0, 2, 4]


def test_group_failure_cancels_and_drains_siblings(model):
    cleaned = []
    async def sibling():
        try:
            await model.sleep(30)
        finally:
            cleaned.append("done")
    async def failing():
        await model.sleep(0)
        raise ValueError("boom")
    async def main():
        async with model.TaskGroup() as group:
            group.create_task(sibling())
            group.create_task(failing())
    with pytest.raises(ExceptionGroup) as captured:
        model.run(main())
    assert [str(error) for error in captured.value.exceptions] == ["boom"]
    assert cleaned == ["done"]


def test_external_cancellation_survives_group_exit(model):
    cleaned = []
    async def child():
        try:
            await model.sleep(30)
        finally:
            cleaned.append(True)
    async def parent():
        async with model.TaskGroup() as group:
            group.create_task(child())
            await model.sleep(30)
    async def main():
        task = model.create_task(parent())
        await model.sleep(0.01)
        task.cancel()
        with pytest.raises(model.CancelledError):
            await task
        assert task.cancelling() == 1
    model.run(main())
    assert cleaned == [True]


def test_tasks_copy_context_and_future_callbacks_are_deferred(model):
    variable = contextvars.ContextVar("task-value", default="outer")
    async def child(value):
        variable.set(value)
        await model.sleep(0)
        return variable.get()
    async def main():
        future = model.Future()
        called = []
        future.add_done_callback(lambda done: called.append(done.result()))
        future.set_result(7)
        assert called == []
        async with model.TaskGroup() as group:
            left = group.create_task(child("left"))
            right = group.create_task(child("right"))
        assert called == [7]
        assert variable.get() == "outer"
        return left.result(), right.result()
    assert model.run(main()) == ("left", "right")


def test_group_early_return_waits_and_rejects_reentry(model):
    seen = []
    group = model.TaskGroup()
    async def child():
        await model.sleep(0)
        seen.append(True)
    async def main():
        async with group:
            group.create_task(child())
            return 9
    assert model.run(main()) == 9
    assert seen == [True]
    with pytest.raises(RuntimeError):
        model.run(group.__aenter__())


def test_group_cancel_before_entry_is_consumed(model):
    group = model.TaskGroup()
    group.cancel()
    async def main():
        async with group:
            await model.sleep(0)
        return model.current_task().cancelling()
    assert model.run(main()) == 0


def test_task_registry_identity_removal_never_uses_user_equality_or_hash(model):
    calls = []
    class AdversarialTask(model.Task):
        def __eq__(self, other):
            calls.append("eq")
            raise AssertionError("private task registry invoked user equality")
        def __hash__(self):
            calls.append("hash")
            raise AssertionError("private task registry invoked user hash")
    async def child(value):
        await model.sleep(0)
        return value
    async def main():
        loop = model.get_running_loop()
        a = AdversarialTask(child(1), loop=loop)
        b = AdversarialTask(child(2), loop=loop)
        registry = model.tasks._scheduled_tasks
        assert registry[id(a)]() is a and registry[id(b)]() is b
        assert await a == 1
        assert await b == 2
        first, second = id(a), id(b)
        del a, b
        # This callback of the loop still holds the task that woke it.
        await model.sleep(0)
        gc.collect()
        assert first not in registry and second not in registry
    model.run(main())
    assert calls == []


def test_done_callback_may_start_a_task(model):
    seen = []
    async def child(value):
        await model.sleep(0)
        return value
    async def main():
        loop = model.get_running_loop()
        owner = model.current_task()
        first = model.create_task(child(1))
        second = model.create_task(child(2))
        assert model.all_tasks() == {owner, first, second}
        created = []
        def on_done(task):
            assert task is first and task not in model.all_tasks()
            # Completion callbacks are deferred, and may reenter the scheduler.
            created.append(loop.create_task(child(3)))
            seen.append(task.result())
            assert created[0] in model.all_tasks()
        first.add_done_callback(on_done)
        assert await first == 1
        assert await second == 2
        assert len(created) == 1
        assert await created[0] == 3
        assert model.all_tasks() == {owner}
    model.run(main())
    assert seen == [1]


def test_task_registry_exception_cancel_and_run_shutdown_ownership(model):
    seen = []
    async def cancelled():
        try:
            await model.sleep(30)
        finally:
            seen.append("cancelled")
    async def fails():
        await model.sleep(0)
        raise ValueError("boom")
    async def main():
        owner = model.current_task()
        a = model.create_task(cancelled())
        b = model.create_task(fails())
        await model.sleep(0)
        a.cancel()
        with pytest.raises(model.CancelledError):
            await a
        with pytest.raises(ValueError, match="boom"):
            await b
        assert model.all_tasks() == {owner}
        # Leave this task pending for run()'s ordered shutdown snapshot.
        model.create_task(cancelled())
        await model.sleep(0)
    model.run(main())
    assert seen == ["cancelled", "cancelled"]
