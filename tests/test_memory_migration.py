"""全局记忆迁移（memory-storage 规格）。"""

import os
import shutil
import time
from pathlib import Path

from fractalclaw.memory import location, migration
from fractalclaw.memory.global_store import GlobalMemoryStore, default_base_path
from fractalclaw.memory.migration import migrate_global_memory


def _make_old(root: Path, n: int = 20) -> Path:
    old = root / "old" / "memory"
    for i in range(n):
        f = old / ("semantic" if i % 2 else "episodic") / f"e{i}.md"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"entry {i}", encoding="utf-8")
    return old


def _snapshot(base: Path) -> dict:
    return {p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob("*") if p.is_file()}


def test_first_migration_copies_and_keeps_old(tmp_path):
    old = _make_old(tmp_path)
    new = tmp_path / "home" / "memory"
    before = _snapshot(old)
    assert migrate_global_memory(old, new) == new
    assert _snapshot(new) == before
    assert _snapshot(old) == before
    assert not list(new.parent.glob("memory.migrating.*"))


def test_existing_new_data_is_not_touched(tmp_path):
    old = _make_old(tmp_path)
    new = tmp_path / "home" / "memory"
    (new / "semantic").mkdir(parents=True)
    (new / "semantic" / "mine.md").write_text("mine", encoding="utf-8")
    assert migrate_global_memory(old, new) == new
    assert list(_snapshot(new)) == ["semantic/mine.md"]


def test_empty_new_directory_still_migrates(tmp_path):
    old = _make_old(tmp_path)
    new = tmp_path / "home" / "memory"
    (new / "semantic").mkdir(parents=True)
    assert migrate_global_memory(old, new) == new
    assert len(_snapshot(new)) == 20


def test_nothing_to_migrate(tmp_path):
    assert migrate_global_memory(tmp_path / "none", tmp_path / "home" / "memory") == (
        tmp_path / "home" / "memory"
    )


def test_mismatch_aborts_and_falls_back(tmp_path, monkeypatch, caplog):
    old = _make_old(tmp_path)
    new = tmp_path / "home" / "memory"
    real_copytree = shutil.copytree

    def lossy(src, dst, *a, **k):
        result = real_copytree(src, dst, *a, **k)
        next(p for p in Path(dst).rglob("*.md")).unlink()
        return result

    monkeypatch.setattr(migration.shutil, "copytree", lossy)
    with caplog.at_level("WARNING"):
        assert migrate_global_memory(old, new) == old
    assert not new.exists()
    assert not list(new.parent.glob("memory.migrating.*"))
    assert "迁移失败" in caplog.text


def test_rename_permission_error_falls_back(tmp_path, monkeypatch):
    old = _make_old(tmp_path)
    new = tmp_path / "home" / "memory"

    def locked(src, dst):
        raise PermissionError("locked")

    monkeypatch.setattr(migration.os, "rename", locked)
    assert migrate_global_memory(old, new) == old
    assert not new.exists()
    assert not list(new.parent.glob("memory.migrating.*"))


def test_stale_temp_is_removed_first(tmp_path):
    old = _make_old(tmp_path)
    new = tmp_path / "home" / "memory"
    stale = new.parent / "memory.migrating.99999"
    (stale / "junk").mkdir(parents=True)
    (stale / "junk" / "x.md").write_text("junk", encoding="utf-8")
    long_ago = time.time() - 3600
    os.utime(stale, (long_ago, long_ago))
    assert migrate_global_memory(old, new) == new
    assert not stale.exists()
    assert "junk/x.md" not in _snapshot(new)


def test_concurrent_loser_uses_existing_target(tmp_path, monkeypatch):
    old = _make_old(tmp_path)
    new = tmp_path / "home" / "memory"
    real_rename = os.rename

    def race(src, dst):
        # 另一个进程在我们改名之前完成了迁移
        shutil.copytree(old, dst)
        return real_rename(src, dst)

    monkeypatch.setattr(migration.os, "rename", race)
    assert migrate_global_memory(old, new) == new
    assert len(_snapshot(new)) == 20
    assert not list(new.parent.glob("memory.migrating.*"))


class TestStoreIntegration:
    def _patch(self, monkeypatch, tmp_path):
        old = _make_old(tmp_path)
        monkeypatch.setattr(location, "LEGACY_CONTENT_PATH", old.parent)
        monkeypatch.setattr("fractalclaw.memory.global_store.LEGACY_CONTENT_PATH", old.parent)
        monkeypatch.setattr(location, "DEFAULT_IN_USER_DIR", True)
        monkeypatch.setenv("FRACTALCLAW_HOME", str(tmp_path / "home"))
        return old

    async def test_default_store_migrates_before_initialize(self, tmp_path, monkeypatch):
        old = self._patch(monkeypatch, tmp_path)
        store = GlobalMemoryStore()
        assert store.base_path == tmp_path / "home" / "memory"
        assert len(_snapshot(store.base_path)) == 20  # 迁移发生在 initialize() 之前
        await store.initialize()
        assert len(_snapshot(old)) == 20

    async def test_explicit_path_never_migrates(self, tmp_path, monkeypatch):
        self._patch(monkeypatch, tmp_path)
        store = GlobalMemoryStore(tmp_path / "p")
        await store.initialize()
        assert store.base_path == tmp_path / "p" / "memory"
        assert not (tmp_path / "home").exists()

    async def test_rollback_hides_new_writes_but_keeps_them(self, tmp_path, monkeypatch):
        old = self._patch(monkeypatch, tmp_path)
        base = default_base_path()
        (base / "semantic" / "new.md").write_text("new", encoding="utf-8")
        # 回退：global_memory_path 指向旧位置的上一级目录
        rolled_back = GlobalMemoryStore(old.parent)
        assert rolled_back.base_path == old
        assert not (old / "semantic" / "new.md").exists()
        assert (base / "semantic" / "new.md").exists()

    def test_legacy_default_unchanged(self, tmp_path, monkeypatch):
        monkeypatch.setattr(location, "DEFAULT_IN_USER_DIR", False)
        assert default_base_path() == location.LEGACY_CONTENT_PATH / "memory"


def test_fresh_temp_of_another_process_is_left_alone(tmp_path):
    old = _make_old(tmp_path)
    new = tmp_path / "home" / "memory"
    other = new.parent / "memory.migrating.12345.abcd"
    other.mkdir(parents=True)
    (other / "partial.md").write_text("x", encoding="utf-8")
    assert migrate_global_memory(old, new) == new
    assert other.exists()


def test_data_appearing_after_check_is_not_deleted(tmp_path, monkeypatch):
    old = _make_old(tmp_path)
    new = tmp_path / "home" / "memory"
    real = migration._has_files
    calls = {"n": 0}

    def racing(base):
        if Path(base) == new:
            calls["n"] += 1
            if calls["n"] == 2:  # 复制之后、清理空目录之前，另一个进程写入了数据
                (new / "semantic").mkdir(parents=True, exist_ok=True)
                (new / "semantic" / "theirs.md").write_text("theirs", encoding="utf-8")
        return real(base)

    monkeypatch.setattr(migration, "_has_files", racing)
    assert migrate_global_memory(old, new) == new
    assert (new / "semantic" / "theirs.md").read_text(encoding="utf-8") == "theirs"
    assert not list(new.parent.glob("memory.migrating.*"))
