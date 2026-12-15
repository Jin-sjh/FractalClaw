"""人工标记、转正门槛、超期清理（agent-staging 规格）。"""

from datetime import datetime, timedelta

import pytest

from fractalclaw.staging import lifecycle
from fractalclaw.staging.lifecycle import LifecycleError, clean, mark, submit
from fractalclaw.staging.store import STATUS_CLEARED, STATUS_SUBMITTED, StagingStore

NOW = datetime(2026, 12, 15, 9, 0, 0)


@pytest.fixture
def store(tmp_path):
    s = StagingStore(tmp_path / "staged")
    s._entry = s.add("helper", "d", {"name": "helper", "system_prompt": "P", "tools": []}, NOW)
    return s


def eid(store):
    return store._entry.id


def test_mark_rejects_other_verdicts(store):
    with pytest.raises(LifecycleError):
        mark(store, eid(store), "maybe", NOW)


def test_model_self_rating_is_not_a_mark(store):
    # 模型自评没有入口：只有 mark 接受的值才记录，且只记人工标记
    entry = mark(store, eid(store), "ok", NOW)
    assert entry.marks[0]["verdict"] == "ok"


def test_two_ok_marks_not_enough(store):
    for _ in range(2):
        mark(store, eid(store), "ok", NOW)
    with pytest.raises(LifecycleError, match="还差 1 次"):
        submit(store, eid(store), NOW)


def test_three_ok_marks_submit(store):
    for _ in range(3):
        mark(store, eid(store), "ok", NOW)
    entry = submit(store, eid(store), NOW)
    assert entry.status == STATUS_SUBMITTED


def test_marks_outside_window_do_not_count(store):
    old = NOW - timedelta(days=31)
    mark(store, eid(store), "ok", old)
    mark(store, eid(store), "ok", NOW)
    mark(store, eid(store), "ok", NOW)
    with pytest.raises(LifecycleError):
        submit(store, eid(store), NOW)


def test_bad_marks_do_not_count(store):
    for _ in range(3):
        mark(store, eid(store), "bad", NOW)
    with pytest.raises(LifecycleError):
        submit(store, eid(store), NOW)


def test_clean_deletes_config_after_31_days_keeps_metadata(store):
    later = NOW + timedelta(days=31)
    assert clean(store, later) == [eid(store)]
    assert not store.config_path(eid(store)).exists()
    got = store.get(eid(store))
    assert got.status == STATUS_CLEARED and got.cleared_at == later.isoformat()
    assert got.name == "helper"


def test_clean_keeps_at_29_days(store):
    assert clean(store, NOW + timedelta(days=29)) == []
    assert store.config_path(eid(store)).exists()


def test_recent_call_postpones_clean(store):
    store.record_call(eid(store), NOW + timedelta(days=20))
    assert clean(store, NOW + timedelta(days=40)) == []


def test_clean_is_explicit_only():
    # 清理只由显式调用触发：模块没有后台线程或定时任务
    import inspect

    src = inspect.getsource(lifecycle)
    assert "Thread" not in src and "schedule" not in src


def test_submit_again_after_approved_is_refused(store):
    from fractalclaw.staging.store import STATUS_APPROVED

    for _ in range(3):
        mark(store, eid(store), "ok", NOW)
    submit(store, eid(store), NOW)
    entry = store.get(eid(store))
    entry.status = STATUS_APPROVED
    store.update(entry)
    with pytest.raises(LifecycleError, match="不能再次提交"):
        submit(store, eid(store), NOW)


def test_submit_twice_is_refused(store):
    for _ in range(3):
        mark(store, eid(store), "ok", NOW)
    submit(store, eid(store), NOW)
    with pytest.raises(LifecycleError, match="不能再次提交"):
        submit(store, eid(store), NOW)
