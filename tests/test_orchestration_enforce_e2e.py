"""v2 在 governance.mode: enforce 与受限命令下的端到端（access-control 规格）。"""

import pytest

from fractalclaw.agent.factory import AgentFactory
from fractalclaw.common.governance import GovernanceConfig
from fractalclaw.monitor.events import EventCollector, EventType, set_event_collector
from tests.fakes import text, tool_call
from tests.test_orchestration_e2e import small_resolver  # noqa: F401
from tests.v2_helpers import RoutedProvider, context, make_root, plan_text, subtask


@pytest.fixture
def collector(tmp_path):
    c = EventCollector(tmp_path)
    c.set_task("t1")
    set_event_collector(c)
    yield c
    set_event_collector(None)


@pytest.fixture
def enforce(monkeypatch):
    monkeypatch.setattr(
        AgentFactory, "_build_governance_config", lambda self: GovernanceConfig(mode="enforce")
    )


async def test_executor_escape_denied_then_run_succeeds(
    tmp_path, collector, small_resolver, enforce  # noqa: F811
):
    outside = tmp_path / "escaped.txt"
    strong = RoutedProvider(default=[plan_text(subtask("a", ["a.py"]))])
    small = RoutedProvider(
        {
            "GOAL-A": [
                tool_call("write", {"file_path": str(outside), "content": "bad"}),
                tool_call("write", {"file_path": "a.py", "content": "ok-a"}),
                tool_call(
                    "bash", {"command": "python -c \"print(open('a.py').read())\""}
                ),
                text("done"),
            ]
        }
    )
    small_resolver["small"] = small
    agent = make_root(strong, tmp_path / "ws")

    result = await agent.run(context())

    assert result.success, result.error
    assert not outside.exists()
    assert (tmp_path / "ws" / "a.py").read_text(encoding="utf-8") == "ok-a"
    collector.stop()
    audits = [e for e in collector.read_events("t1") if e.event_type is EventType.AUDIT]
    denied = [e for e in audits if e.metadata.get("decision") == "denied"]
    assert len(denied) == 1 and denied[0].metadata["tool"] == "write"
    # 合法的自查命令没有被拒绝
    assert not [e for e in audits if e.metadata.get("kind") == "command_denied"]
