import queue
import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.tasks import busy_message, ensure_free
from app.models import TaskStatus


class FakeSession:
    def __init__(self, tasks):
        self.tasks = tasks

    async def get(self, _model, task_id):
        return self.tasks.get(task_id)


def runner(current=None, waiting=()):
    q = queue.Queue()
    for t in waiting:
        q.put(t)
    return SimpleNamespace(current=current, q=q)


async def test_free_when_nothing_runs():
    assert await busy_message(FakeSession({}), runner()) is None


async def test_refuses_while_order_waits_for_approval():
    tid = uuid.uuid4()
    task = SimpleNamespace(query="Mac Mini 1TB", site="amazon", status=TaskStatus.awaiting_approval)
    msg = await busy_message(FakeSession({tid: task}), runner(current=tid))
    assert "Mac Mini 1TB" in msg and "waiting for your approval" in msg
    with pytest.raises(HTTPException) as e:
        await ensure_free(FakeSession({tid: task}), runner(current=tid))
    assert e.value.status_code == 409


async def test_counts_a_task_waiting_to_start():
    tid = uuid.uuid4()
    task = SimpleNamespace(query="keyboard", site="amazon", status=TaskStatus.queued)
    assert "keyboard" in await busy_message(FakeSession({tid: task}), runner(waiting=[tid]))
