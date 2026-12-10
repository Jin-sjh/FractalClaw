"""兜底事件（execution-trace 规格"兜底事件"）。"""

from pathlib import Path

import pytest

from fractalclaw.agent.base import AgentContext
from fractalclaw.monitor.events import EventCollector, EventType, FractalEvent, set_event_collector

from tests.fakes import make_fake_tool, text, tool_call
from tests.test_agent_loop import execute_self, make_agent


@pytest.fixture
def collector(tmp_path):
    c = EventCollector(tmp_path)
    c.set_task("t1")
    set_event_collector(c)
    yield c
    set_event_collector(None)


def fallbacks(collector):
    collector.stop()
    return [e for e in collector.read_events("t1") if e.event_type is EventType.FALLBACK]


class TestAgentFallbacks:
    async def test_plan_phase1_unparsable(self, collector):
        agent, _ = make_agent([text("this is not json at all")])
        phase1 = await agent._plan_phase1(AgentContext(task="t"))

        assert phase1["needs_subagents"] is False
        [event] = fallbacks(collector)
        assert event.metadata["fallback"] == "plan_parse_failed"
        assert event.metadata["reason"]
        assert event.agent_id == agent.id

    async def test_tool_arguments_unparsable(self, collector):
        agent, _ = make_agent([tool_call("fake", "{not json"), text("done")])
        await execute_self(agent)
        [event] = fallbacks(collector)
        assert event.metadata["fallback"] == "tool_args_invalid_json"
        assert event.metadata["tool"] == "fake"

    async def test_output_from_fallback_concatenation(self, collector):
        tool = make_fake_tool("fake", output="tool-output")
        agent, _ = make_agent([tool_call("fake", {"value": "1"}), text("")], tools=[tool])
        result = await execute_self(agent)
        assert result.metadata["output_fallback"] is True
        [event] = fallbacks(collector)
        assert event.metadata["fallback"] == "output_fallback"


class TestConfigGeneratorFallback:
    def _generator(self, tmp_path, provider=None):
        from fractalclaw.agent.config_generator import AgentConfigGenerator

        return AgentConfigGenerator(config_dir=tmp_path, global_settings={}, llm_provider=provider)

    async def test_no_provider(self, collector, tmp_path):
        result = await self._generator(tmp_path)._analyze_requirement_with_llm("写一个爬虫")
        assert isinstance(result, dict)
        [event] = fallbacks(collector)
        assert event.metadata["fallback"] == "config_generation_fallback"

    async def test_llm_failure(self, collector, tmp_path):
        class Broken:
            async def complete(self, *args, **kwargs):
                raise RuntimeError("provider down")

            async def stream(self, *args, **kwargs):
                raise RuntimeError("provider down")
                yield ""

        await self._generator(tmp_path, Broken())._analyze_requirement_with_llm("写一个爬虫")
        events = fallbacks(collector)
        assert [e.metadata["fallback"] for e in events] == ["config_generation_fallback"]
        assert "provider down" in events[0].metadata["reason"]


class TestFactoryUnknownTool:
    def test_unknown_tool_skipped(self, collector):
        from fractalclaw.agent.factory import AgentFactory

        factory = AgentFactory(Path(__file__).parent.parent / "configs")
        agent = factory.create_from_dict(
            {"name": "A", "description": "d", "role": "worker", "tools": [{"name": "read_file"}, {"name": "no_such_tool_xyz"}]}
        )

        assert agent.tools.get_tool("no_such_tool_xyz") is None
        [event] = fallbacks(collector)
        assert event.metadata["fallback"] == "unknown_tool_skipped"
        assert event.metadata["tool"] == "no_such_tool_xyz"


class TestTraceWriteFallback:
    def test_failure_counted_and_reported_after_recovery(self, tmp_path):
        collector = EventCollector(tmp_path)
        collector.set_task("t1")
        good_file = collector._event_file
        collector._event_file = tmp_path  # 写入失败
        collector.emit(FractalEvent(event_type=EventType.AUDIT, message="lost"))
        assert collector.write_failures == 1

        collector._event_file = good_file  # 恢复写入
        collector.emit(FractalEvent(event_type=EventType.AUDIT, message="after"))

        events = collector.read_events("t1")
        notices = [e for e in events if e.event_type is EventType.FALLBACK]
        assert len(notices) == 1
        assert notices[0].metadata["fallback"] == "trace_write_failed"
        assert notices[0].metadata["failures"] == 1
        assert notices[0].metadata["lost_events"] == 1
        assert [e.message for e in events if e.event_type is EventType.AUDIT] == ["after"]
