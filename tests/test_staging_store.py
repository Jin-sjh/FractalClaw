"""暂存存储与元数据索引（agent-staging 规格）。"""

from datetime import datetime

import pytest

from fractalclaw.staging.store import STATUS_CLEARED, StagingStore

NOW = datetime(2026, 12, 15, 9, 0, 0)


def cfg(name="helper"):
    return {"name": name, "system_prompt": "P", "tools": [{"name": "read"}]}


def test_add_writes_config_and_index(tmp_path):
    store = StagingStore(tmp_path / "staged")
    entry = store.add("helper", "整理日志的 agent", cfg(), NOW)
    assert store.config_path(entry.id).exists()
    got = store.get(entry.id)
    assert got.name == "helper" and got.call_count == 0 and got.status == "staged"
    assert store.read_config(entry.id)["system_prompt"] == "P"


def test_same_content_is_not_duplicated(tmp_path):
    store = StagingStore(tmp_path / "staged")
    a = store.add("helper", "d", cfg(), NOW)
    b = store.add("helper", "d", cfg(), NOW)
    assert a.id == b.id and len(store.entries()) == 1


def test_record_call_updates_count_and_last_called(tmp_path):
    store = StagingStore(tmp_path / "staged")
    e = store.add("helper", "d", cfg(), NOW)
    store.record_call(e.id, NOW)
    store.record_call(e.id, NOW)
    got = store.get(e.id)
    assert got.call_count == 2 and got.last_called_at == NOW.isoformat()


def test_cleared_keeps_metadata_only(tmp_path):
    store = StagingStore(tmp_path / "staged")
    e = store.add("helper", "d", cfg(), NOW)
    e.status = STATUS_CLEARED
    e.cleared_at = NOW.isoformat()
    store.update(e)
    with pytest.raises(FileNotFoundError):
        store.read_config(e.id)
    assert store.get(e.id).cleared_at == NOW.isoformat()


def test_unknown_id(tmp_path):
    with pytest.raises(KeyError):
        StagingStore(tmp_path / "staged").get("nope")


def test_regenerating_cleared_content_restores_config(tmp_path):
    store = StagingStore(tmp_path / "staged")
    e = store.add("helper", "d", cfg(), NOW)
    store.record_call(e.id, NOW)
    cleared = store.get(e.id)
    cleared.status = STATUS_CLEARED
    cleared.cleared_at = NOW.isoformat()
    store.update(cleared)
    store.config_path(e.id).unlink()

    again = store.add("helper", "d", cfg(), NOW)
    assert again.id == e.id
    assert again.status == "staged" and again.cleared_at is None
    assert again.call_count == 1  # 元数据保留
    assert store.config_path(e.id).exists()
