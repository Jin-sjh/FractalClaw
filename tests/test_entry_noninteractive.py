"""`fractal task` 的无人值守运行（I-005）：没有控制台时退回普通打印，且不等待人工确认。"""

import asyncio

import pytest
from typer.testing import CliRunner

from fractalclaw.entry import main as entry_main


class TestCprintFallback:
    def test_falls_back_to_plain_text_without_a_console(self, monkeypatch, capsys):
        def broken(*args, **kwargs):
            raise RuntimeError("NoConsoleScreenBufferError")

        monkeypatch.setattr(entry_main, "print_formatted_text", broken)

        entry_main.cprint("  \033[38;5;51m意图结果\033[0m")

        out = capsys.readouterr().out
        assert "意图结果" in out
        assert "\033[" not in out


def _app(auto_confirm):
    app = entry_main.FractalClawApp.__new__(entry_main.FractalClawApp)
    app._pending_confirmation = False
    app._confirmation_queue = asyncio.Queue()
    app.auto_confirm = auto_confirm
    return app


class TestAutoConfirm:
    async def test_intent_is_confirmed_without_waiting_for_input(self):
        app = _app(True)
        result = await asyncio.wait_for(app._confirm_intent(), timeout=2)
        assert result == (True, None)
        assert app._pending_confirmation is False

    async def test_execution_is_confirmed_without_waiting_for_input(self):
        app = _app(True)
        assert await asyncio.wait_for(app._confirm_execution(), timeout=2) is True

    async def test_interactive_default_still_waits_for_the_user(self):
        app = _app(False)
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(app._confirm_intent(), timeout=0.2)

    def test_default_is_interactive(self):
        assert entry_main.FractalClawApp.auto_confirm is False


class TestTaskCommand:
    def test_task_command_turns_auto_confirm_on(self, monkeypatch):
        from fractalclaw.agent.base import AgentResult
        from fractalclaw.entry.cli import app as cli_app

        seen = {}

        class FakeApp:
            auto_confirm = False

            async def initialize(self):
                seen["auto_confirm"] = self.auto_confirm

            async def process_user_input(self, text):
                return AgentResult(success=True, output="ok")

        monkeypatch.setattr(entry_main, "FractalClawApp", FakeApp)
        monkeypatch.setenv("DEFAULT_PROVIDER", "deepseek")
        monkeypatch.setenv("DEFAULT_MODEL", "m")

        result = CliRunner().invoke(cli_app, ["task", "do it"])

        assert result.exit_code == 0, result.output
        assert seen["auto_confirm"] is True
