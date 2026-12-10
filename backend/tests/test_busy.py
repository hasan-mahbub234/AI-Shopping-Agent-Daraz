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
    task = SimpleNamespace(query="Mac Mini 1TB", site="daraz", status=TaskStatus.awaiting_approval)
    msg = await busy_message(FakeSession({tid: task}), runner(current=tid))
    assert "Mac Mini 1TB" in msg and "waiting for your approval" in msg
    with pytest.raises(HTTPException) as e:
        await ensure_free(FakeSession({tid: task}), runner(current=tid))
    assert e.value.status_code == 409


async def test_counts_a_task_waiting_to_start():
    tid = uuid.uuid4()
    task = SimpleNamespace(query="keyboard", site="daraz", status=TaskStatus.queued)
    assert "keyboard" in await busy_message(FakeSession({tid: task}), runner(waiting=[tid]))


def test_signin_browser_refused_while_an_order_runs():
    from app.agent.runner import TaskRunner
    from app.agent.types import AgentError
    from app.config import Settings

    r = TaskRunner(Settings())
    r.current = uuid.uuid4()
    with pytest.raises(AgentError, match="order is running"):
        r.open_signin()
    assert not r.signin_open
    r.close_signin()  # nothing open: no-op
