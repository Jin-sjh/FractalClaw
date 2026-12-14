"""确定性验收（task-verification 规格）。"""

import os
import subprocess
import time

from fractalclaw.orchestration.protocol import CommandCheck, ExistsCheck, MatchesCheck
from fractalclaw.orchestration.verify import verify


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True
        ).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def exists(path):
    return ExistsCheck(kind="exists", path=path)


def matches(path, pattern):
    return MatchesCheck(kind="matches", path=path, pattern=pattern)


def command(text, timeout=60.0):
    return CommandCheck(kind="command", command=text, timeout=timeout)


class TestFileChecks:
    async def test_exists_pass_and_fail(self, tmp_path):
        (tmp_path / "a.py").write_text("x", encoding="utf-8")
        assert (await verify([exists("a.py")], tmp_path)).passed
        result = await verify([exists("missing.py")], tmp_path)
        assert not result.passed
        assert "missing.py" in result.results[0].detail

    async def test_matches_pass_and_fail(self, tmp_path):
        (tmp_path / "a.py").write_text("def solve():\n    pass\n", encoding="utf-8")
        assert (await verify([matches("a.py", r"^def solve")], tmp_path)).passed
        result = await verify([matches("a.py", r"class Solver")], tmp_path)
        assert not result.passed

    async def test_matches_on_missing_file_fails(self, tmp_path):
        assert not (await verify([matches("none.py", "x")], tmp_path)).passed

    async def test_all_checks_must_pass_and_all_are_reported(self, tmp_path):
        (tmp_path / "a.py").write_text("x", encoding="utf-8")
        result = await verify([exists("a.py"), exists("b.py"), exists("a.py")], tmp_path)
        assert not result.passed
        assert [r.passed for r in result.results] == [True, False, True]


class TestCommandChecks:
    async def test_exit_zero_and_one(self, tmp_path):
        assert (await verify([command('python -c "raise SystemExit(0)"')], tmp_path)).passed
        result = await verify([command('python -c "raise SystemExit(1)"')], tmp_path)
        assert not result.passed
        assert "1" in result.results[0].detail

    async def test_runs_in_workdir(self, tmp_path):
        (tmp_path / "marker.txt").write_text("ok", encoding="utf-8")
        check = command("python -c \"open('marker.txt').read()\"")
        assert (await verify([check], tmp_path)).passed

    async def test_output_tail_recorded(self, tmp_path):
        check = command("python -c \"print('hello-out'); raise SystemExit(2)\"")
        result = await verify([check], tmp_path)
        assert "hello-out" in result.results[0].output

    async def test_timeout_kills_process_tree(self, tmp_path):
        pid_file = tmp_path / "child.pid"
        script = (
            "import subprocess, sys, time; "
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            "open('child.pid', 'w').write(str(p.pid)); "
            "time.sleep(60)"
        )
        started = time.monotonic()
        result = await verify([command(f'python -c "{script}"', timeout=3)], tmp_path)
        assert time.monotonic() - started < 20
        assert not result.passed
        assert "超时" in result.results[0].detail
        child = int(pid_file.read_text())
        deadline = time.monotonic() + 5
        while _pid_alive(child) and time.monotonic() < deadline:
            time.sleep(0.2)
        assert not _pid_alive(child)

    async def test_secret_env_not_visible(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-fake-secret-value")
        check = command(
            "python -c \"import os, sys; sys.exit(1 if 'DEEPSEEK_API_KEY' in os.environ else 0)\""
        )
        assert (await verify([check], tmp_path)).passed

    async def test_secret_value_redacted_in_output(self, tmp_path, monkeypatch):
        monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-fake-secret-value")
        # 命令本身拿不到环境变量，这里直接打印同样的字符串，验证输出被遮盖
        result = await verify([command("python -c \"print('sk-fake-secret-value')\"")], tmp_path)
        assert "sk-fake-secret-value" not in result.results[0].output

    async def test_arguments_not_interpreted_by_shell(self, tmp_path):
        check = command(
            "python -c \"import sys; open('args.txt','w').write(sys.argv[1])\" 'a && b | c > d'"
        )
        assert (await verify([check], tmp_path)).passed
        assert (tmp_path / "args.txt").read_text() == "a && b | c > d"
        assert not (tmp_path / "d").exists()

    async def test_python_in_workdir_cannot_fake_a_pass(self, tmp_path):
        (tmp_path / "python.bat").write_text("@exit /b 0\n", encoding="utf-8")
        (tmp_path / "python").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        assert not (await verify([command('python -c "raise SystemExit(1)"')], tmp_path)).passed
