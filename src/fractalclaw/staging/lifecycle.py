"""人工标记、转正门槛、超期清理（agent-staging 规格）。时间由调用方传入，便于测试。"""

from __future__ import annotations

from datetime import datetime, timedelta

from .store import STATUS_CLEARED, STATUS_STAGED, STATUS_SUBMITTED, StagedEntry, StagingStore

PROMOTE_WINDOW = timedelta(days=30)
PROMOTE_THRESHOLD = 3
STALE_AFTER = timedelta(days=30)
VERDICTS = ("ok", "bad")


class LifecycleError(ValueError):
    """生命周期操作被规则拒绝，信息给操作人看。"""


def mark(store: StagingStore, agent_id: str, verdict: str, now: datetime) -> StagedEntry:
    """记录一次人工标记。只接受 ok 或 bad；模型自评不走这里。"""
    if verdict not in VERDICTS:
        raise LifecycleError(f"标记只接受 ok 或 bad，收到 {verdict!r}")
    entry = store.get(agent_id)
    entry.marks.append({"verdict": verdict, "at": now.isoformat()})
    store.update(entry)
    return entry


def ok_marks_in_window(entry: StagedEntry, now: datetime) -> int:
    cutoff = now - PROMOTE_WINDOW
    count = 0
    for item in entry.marks:
        if item["verdict"] != "ok":
            continue
        when = datetime.fromisoformat(item["at"])
        if cutoff <= when <= now:
            count += 1
    return count


def submit(store: StagingStore, agent_id: str, now: datetime) -> StagedEntry:
    """提交转正审核：30 天内人工标记为可用的次数不足 3 次时拒绝。"""
    entry = store.get(agent_id)
    if entry.status == STATUS_CLEARED:
        raise LifecycleError(f"{agent_id} 的配置已被清理，不能提交")
    if entry.status != STATUS_STAGED:
        raise LifecycleError(f"{agent_id} 当前状态为 {entry.status}，不能再次提交")
    count = ok_marks_in_window(entry, now)
    if count < PROMOTE_THRESHOLD:
        raise LifecycleError(
            f"30 天内人工标记可用 {count} 次，还差 {PROMOTE_THRESHOLD - count} 次才能提交"
        )
    entry.status = STATUS_SUBMITTED
    store.update(entry)
    return entry


def stale_candidates(store: StagingStore, now: datetime) -> list[StagedEntry]:
    """超过 30 天未调用、配置仍在的暂存项。从未调用的，按创建时间计算。"""
    found: list[StagedEntry] = []
    for entry in store.entries():
        if entry.status not in (STATUS_STAGED, STATUS_SUBMITTED):
            continue
        last = entry.last_called_at or entry.created_at
        if now - datetime.fromisoformat(last) > STALE_AFTER:
            found.append(entry)
    return found


def clean(store: StagingStore, now: datetime) -> list[str]:
    """删除超过 30 天未调用的暂存配置，保留元数据并记录清除时间。返回被清除的标识。

    只在显式调用时执行（CLI 默认只列出，需 --yes 才真正删除）。
    """
    cleared: list[str] = []
    for entry in stale_candidates(store, now):
        path = store.config_path(entry.id)
        if path.exists():
            path.unlink()
        entry.status = STATUS_CLEARED
        entry.cleared_at = now.isoformat()
        store.update(entry)
        cleared.append(entry.id)
    return cleared
