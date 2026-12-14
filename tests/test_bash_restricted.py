"""受限的命令执行（access-control 规格）。这不是沙箱。"""

import os
import sys

import pytest

from fractalclaw.common.commands import CommandDeniedError, resolve_restricted
from fractalclaw.common.governance import Authorization
from fractalclaw.tools.builtin import BashTool
from fractalclaw.tools.manager import ToolConfig, ToolManager, ToolStatus


def _manager(workspace, audits, mode="enforce", level="restricted", allow=("python",)):
    manager = ToolManager(ToolConfig(), workspace_path=str(workspace))
    manager.register_tool(BashTool())
    manager.set_audit_callback(audits.append)
    w = str(workspace)
    manager.set_authorization(
        Authorization(
            mode=mode,
            readable=(w,),
            writable=(w,),
            command_level=level,
            command_allowlist=allow,
        )
    )
    return manager


@pytest.fixture
def ws(tmp_path):
    w = tmp_path / "ws"
    w.mkdir()
    return w


class TestResolve:
    def test_python_is_current_interpreter(self, ws):
        argv = resolve_restricted("python x.py", ["python"], str(ws))
        assert argv == [sys.executable, "x.py"]

    def test_not_in_allowlist(self, ws):
        with pytest.raises(CommandDeniedError):
            resolve_restricted("curl http://example.com", ["python"], str(ws))

    @pytest.mark.parametrize("cmd", ["./python x.py", "sub/python x.py", "C:\\x\\python x.py"])
    def test_path_in_name_denied(self, ws, cmd):
        with pytest.raises(CommandDeniedError):
            resolve_restricted(cmd, ["python"], str(ws))

    def test_empty_denied(self, ws):
        with pytest.raises(CommandDeniedError):
            resolve_restricted("  ", ["python"], str(ws))

    def test_other_name_resolved_off_workspace_path(self, ws):
        fake = ws / ("tool.exe" if os.name == "nt" else "tool")
        fake.write_text("x", encoding="utf-8")
        fake.chmod(0o755)
        with pytest.raises(CommandDeniedError):
            resolve_restricted("tool", ["tool"], str(ws), path_env=str(ws))

    def test_shell_operators_are_plain_args(self, ws):
        argv = resolve_restricted("python -c x && echo hi", ["python"], str(ws))
        assert argv[1:] == ["-c", "x", "&&", "echo", "hi"]


class TestBashEnforce:
    async def test_closed_denies(self, ws):
        audits = []
        call = await _manager(ws, audits, level="closed").execute("bash", {"command": "echo hi"})
        assert call.status in (ToolStatus.FAILED, ToolStatus.SUCCESS)
        assert call.result is not None and "拒绝" in call.result.output
        assert audits[0]["decision"] == "denied"

    async def test_not_allowlisted_denied(self, ws):
        audits = []
        call = await _manager(ws, audits).execute("bash", {"command": "curl http://example.com"})
        assert "拒绝" in call.result.output
        assert audits[0]["decision"] == "denied"

    async def test_runs_in_workspace_with_python(self, ws):
        call = await _manager(ws, []).execute(
            "bash", {"command": 'python -c "import os; print(os.getcwd())"'}
        )
        assert call.status == ToolStatus.SUCCESS
        assert str(ws.resolve()).lower() in call.result.output.lower()

    async def test_planted_python_not_executed(self, ws):
        name = "python.exe" if os.name == "nt" else "python"
        (ws / name).write_text("planted", encoding="utf-8")
        if os.name == "nt":
            (ws / "python.bat").write_text("@echo PLANTED\r\n", encoding="utf-8")
        call = await _manager(ws, []).execute("bash", {"command": 'python -c "print(42)"'})
        assert "42" in call.result.output
        assert "PLANTED" not in call.result.output

    async def test_no_shell_operators(self, ws):
        call = await _manager(ws, []).execute(
            "bash", {"command": 'python -c "import sys; print(sys.argv[1:])" && echo hi'}
        )
        assert "'&&'" in call.result.output and "'hi'" in call.result.output

    async def test_cwd_and_env_ignored(self, ws, tmp_path, monkeypatch):
        other = tmp_path / "other"
        other.mkdir()
        call = await _manager(ws, []).execute(
            "bash",
            {
                "command": (
                    "python -c \"import os; print(os.getcwd()); print(os.environ.get('ZZ'))\""
                ),
                "cwd": str(other),
                "env": {"ZZ": "set"},
            },
        )
        assert str(ws.resolve()).lower() in call.result.output.lower()
        assert "None" in call.result.output

    async def test_secret_scrubbed_and_audited_once(self, ws, monkeypatch):
        monkeypatch.setenv("OPENAI_API_KEY", "sk-test-value-1234567890")
        audits = []
        manager = _manager(ws, audits)
        command = 'python -c "import os; print(os.environ.get(\'OPENAI_API_KEY\'))"'
        first = await manager.execute("bash", {"command": command})
        await manager.execute("bash", {"command": command})
        assert "sk-test" not in first.result.output
        scrubbed = [a for a in audits if a["kind"] == "secret_env_scrubbed"]
        assert len(scrubbed) == 1 and "OPENAI_API_KEY" in scrubbed[0]["names"]
        assert "sk-test" not in repr(scrubbed[0])

    async def test_timeout_still_applies(self, ws):
        call = await _manager(ws, []).execute(
            "bash", {"command": 'python -c "import time; time.sleep(20)"', "timeout": 1}
        )
        assert "timed out" in call.result.output


class TestBashAuditMode:
    async def test_allowed_with_event(self, ws):
        audits = []
        call = await _manager(ws, audits, mode="audit").execute(
            "bash", {"command": 'python -c "print(1)" && echo hi'}
        )
        assert call.status == ToolStatus.SUCCESS
        # python 在白名单内，shell 照常：不产生策略事件
        assert [a for a in audits if a["kind"] == "command_outside_policy"] == []

    async def test_outside_policy_runs_and_is_recorded(self, ws):
        audits = []
        call = await _manager(ws, audits, mode="audit").execute("bash", {"command": "echo hello"})
        assert call.status == ToolStatus.SUCCESS and "hello" in call.result.output
        event = [a for a in audits if a["kind"] == "command_outside_policy"][0]
        assert event["decision"] == "allowed"

    async def test_no_authorization_unchanged(self, ws):
        manager = ToolManager(ToolConfig(), workspace_path=str(ws))
        manager.register_tool(BashTool())
        call = await manager.execute("bash", {"command": "echo hello"})
        assert "hello" in call.result.output


def test_batch_script_in_allowlist_denied(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "tool.bat").write_text("@echo hi\r\n", encoding="utf-8")
    with pytest.raises(CommandDeniedError):
        resolve_restricted("tool", ["tool"], str(tmp_path / "ws"), path_env=str(bindir))
