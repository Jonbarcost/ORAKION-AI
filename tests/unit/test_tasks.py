import pytest

from orakion.core.tasks import TaskStore
from orakion.errors import InvalidTransition
from orakion.storage.db import LOCAL_USER_ID, open_database


@pytest.fixture
def store(tmp_path):
    return TaskStore(open_database(tmp_path / "t.sqlite3"))


def test_valid_lifecycle_records_steps(store):
    t = store.create(user_id=LOCAL_USER_ID, session_id=None, kind="chat", mode="equilibrado", budget={"a": 1})
    store.transition(t["id"], "running")
    store.transition(t["id"], "succeeded")
    got = store.get(t["id"])
    assert got["state"] == "succeeded"
    assert [s["to_state"] for s in got["steps"]] == ["pending", "running", "succeeded"]
    assert got["budget"] == {"a": 1}


def test_terminal_states_are_final(store):
    t = store.create(user_id=LOCAL_USER_ID, session_id=None, kind="chat", mode="x", budget={})
    store.transition(t["id"], "cancelled")
    with pytest.raises(InvalidTransition):
        store.transition(t["id"], "running")


def test_pending_cannot_succeed_directly(store):
    t = store.create(user_id=LOCAL_USER_ID, session_id=None, kind="chat", mode="x", budget={})
    with pytest.raises(InvalidTransition):
        store.transition(t["id"], "succeeded")


def test_recover_interrupted(store):
    a = store.create(user_id=LOCAL_USER_ID, session_id=None, kind="chat", mode="x", budget={})
    store.transition(a["id"], "running")
    b = store.create(user_id=LOCAL_USER_ID, session_id=None, kind="chat", mode="x", budget={})
    store.transition(b["id"], "running")
    store.transition(b["id"], "succeeded")
    assert store.recover_interrupted() == [a["id"]]
    assert store.get(a["id"])["state"] == "interrupted"
    assert store.get(b["id"])["state"] == "succeeded"


def test_task_scoped_by_user(store):
    from orakion.errors import NotFound

    t = store.create(user_id=LOCAL_USER_ID, session_id=None, kind="chat", mode="x", budget={})
    with pytest.raises(NotFound):
        store.get(t["id"], user_id="usr_other")
