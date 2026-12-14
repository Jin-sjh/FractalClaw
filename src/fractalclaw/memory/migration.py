"""全局记忆从旧位置迁移到用户目录：只复制，先写临时目录、核对后才改名，失败回到旧位置。"""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)

TEMP_PREFIX = "memory.migrating"


def _files(base: Path) -> dict[str, int]:
    """目录下全部文件的相对路径（POSIX 形式）到大小的映射。"""
    return {
        path.relative_to(base).as_posix(): path.stat().st_size
        for path in base.rglob("*")
        if path.is_file()
    }


def _has_files(base: Path) -> bool:
    return base.is_dir() and any(p.is_file() for p in base.rglob("*"))


def migrate_global_memory(old_base: Path, new_base: Path) -> Path:
    """返回应使用的全局记忆目录：迁移成功或无需迁移时是 new_base，失败时是 old_base。

    触发条件：new_base 下没有任何文件（不存在或只有空目录），old_base 下有文件。
    必须在存储初始化（会建空目录）之前调用。
    """
    old_base, new_base = Path(old_base), Path(new_base)
    if _has_files(new_base):
        return new_base
    if not _has_files(old_base):
        return new_base

    parent = new_base.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
        # 上次被强制结束遗留的临时目录
        for stale in parent.glob(f"{TEMP_PREFIX}.*"):
            shutil.rmtree(stale, ignore_errors=True)
    except OSError as exc:
        logger.warning("全局记忆迁移无法开始，继续使用旧位置：%s", exc)
        return old_base

    temp = parent / f"{TEMP_PREFIX}.{os.getpid()}"
    try:
        shutil.copytree(old_base, temp)
        expected = _files(old_base)
        actual = _files(temp)
        if expected != actual:
            missing = sorted(set(expected) - set(actual))[:3]
            raise OSError(
                f"复制后核对不一致（旧 {len(expected)} 个文件，新 {len(actual)} 个，缺 {missing}）"
            )
        if new_base.exists():
            # 只剩空目录：Windows 上改名到已存在的目录会失败
            shutil.rmtree(new_base)
        try:
            os.rename(temp, new_base)
        except OSError:
            if _has_files(new_base):
                # 另一个进程已经完成迁移
                shutil.rmtree(temp, ignore_errors=True)
                return new_base
            raise
    except OSError as exc:
        logger.warning("全局记忆迁移失败，继续使用旧位置，下次启动再试：%s", exc)
        shutil.rmtree(temp, ignore_errors=True)
        return old_base

    logger.info("全局记忆已复制到 %s，旧位置 %s 保留", new_base, old_base)
    return new_base
