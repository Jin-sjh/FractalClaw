"""路径判定函数。"""

import os
from pathlib import Path

import pytest

from fractalclaw.common.paths import judge_path


def test_workspace_itself_is_inside(tmp_path):
    result = judge_path(str(tmp_path), tmp_path)
    assert result.inside
    assert result.resolved == tmp_path.resolve()


def test_relative_path_resolves_against_workspace(tmp_path):
    result = judge_path("a/b.txt", tmp_path)
    assert result.inside
    assert result.resolved == (tmp_path / "a" / "b.txt").resolve()


def test_absolute_path_inside(tmp_path):
    result = judge_path(str(tmp_path / "x.txt"), tmp_path)
    assert result.inside


def test_dotdot_escapes_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    result = judge_path(str(ws / "sub" / ".." / ".." / "x.txt"), ws)
    assert not result.inside
    assert result.resolved == (tmp_path / "x.txt").resolve()


def test_relative_dotdot_escapes_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    assert not judge_path("sub/../../x.txt", ws).inside


def test_sibling_with_same_prefix_is_outside(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (tmp_path / "ws2").mkdir()
    assert not judge_path(str(tmp_path / "ws2" / "x.txt"), ws).inside


def test_symlink_pointing_outside(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    link = ws / "link"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        if os.name != "nt":
            pytest.skip(f"当前环境不能创建符号链接：{exc}")
        # Windows 没有权限创建符号链接时，用不需要权限的目录联接代替
        import subprocess

        done = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
            capture_output=True,
        )
        if done.returncode != 0:
            pytest.skip("当前环境既不能创建符号链接也不能创建目录联接")
    assert not judge_path(str(link / "x.txt"), ws).inside


def test_workspace_given_as_string(tmp_path):
    assert judge_path("x.txt", str(tmp_path)).inside


def test_returns_original_path(tmp_path):
    result = judge_path("a/../b.txt", tmp_path)
    assert result.original == "a/../b.txt"
    assert isinstance(result.resolved, Path)
