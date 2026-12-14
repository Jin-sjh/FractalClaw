"""执行追踪（execution-trace 规格）。"""

import json

from fractalclaw.monitor.events import (
    FALLBACK_PLAN_VALIDATION_FAILED,
    EventCollector,
    EventType,
    FractalEvent,
)


class TestEventModel:
    def test_new_event_types(self):
        assert EventType("llm_call") is EventType.LLM_CALL
        assert EventType("run_finished") is EventType.RUN_FINISHED
        assert EventType("fallback") is EventType.FALLBACK
        assert EventType("audit") is EventType.AUDIT

    def test_new_fields_round_trip(self, tmp_path):
        collector = EventCollector(tmp_path)
        collector.set_task("t1")
        collector.emit(
            FractalEvent(
                event_type=EventType.LLM_CALL,
                task_id="t1",
                agent_id="a1",
                span_id="span_1",
                content_ref="t1/content/span_1.json",
                metadata={"input_tokens": 100},
            )
        )
        collector.stop()

        events = collector.read_events("t1")
        assert len(events) == 1
        assert events[0].event_type is EventType.LLM_CALL
        assert events[0].span_id == "span_1"
        assert events[0].content_ref == "t1/content/span_1.json"
        assert events[0].metadata == {"input_tokens": 100}

    def test_old_event_lines_still_read(self, tmp_path):
        monitor = tmp_path / ".monitor"
        monitor.mkdir()
        old = {
            "event_type": "tool_called", "timestamp": "2026-01-01T00:00:00", "event_id": "evt_1",
            "task_id": "t1", "agent_id": "a1", "agent_name": "A", "agent_role": "root",
            "parent_agent_id": None, "depth": 0, "branch_path": "root", "state": None,
            "tool_name": "read", "wave_id": None, "success": None, "message": "", "metadata": {},
        }
        (monitor / "t1_events.jsonl").write_text(json.dumps(old) + "\n", encoding="utf-8")

        events = EventCollector(tmp_path).read_events("t1")
        assert len(events) == 1
        assert events[0].tool_name == "read"
        assert events[0].span_id is None
        assert events[0].content_ref is None

    def test_unknown_extra_fields_are_ignored(self, tmp_path):
        monitor = tmp_path / ".monitor"
        monitor.mkdir()
        line = {"event_type": "audit", "task_id": "t1", "future_field": 1}
        (monitor / "t1_events.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")
        events = EventCollector(tmp_path).read_events("t1")
        assert [e.event_type for e in events] == [EventType.AUDIT]


# ---- 模型调用、工具调用和审计的事件（任务 5.2）

import pytest

from fractalclaw.agent.base import AgentContext
from fractalclaw.common.run_context import RunContext
from fractalclaw.monitor.events import set_event_collector

from tests.fakes import make_fake_tool, text, tool_call
from tests.test_run_lifecycle import make_root


@pytest.fixture
def collector(tmp_path):
    c = EventCollector(tmp_path)
    c.set_task("t1")
    set_event_collector(c)
    yield c
    set_event_collector(None)


def _events(collector, event_type):
    collector.stop()
    return [e for e in collector.read_events("t1") if e.event_type is event_type]


class TestSpans:
    async def test_child_tool_call_traces_to_root(self, collector):
        run = RunContext(run_id="t1")
        root, _ = make_root([text("unused")], name="Root")
        child, _ = make_root([tool_call("fake", {"value": "1"}), text("done")] + [text("ok")] * 3, name="Child")
        root.add_child(child)

        await child.run(AgentContext(task="c", parent_id=root.id, depth=1, metadata={"run_context": run}))

        called = _events(collector, EventType.TOOL_CALLED)
        results = [e for e in collector.read_events("t1") if e.event_type is EventType.TOOL_RESULT]
        assert len(called) == 1 and len(results) == 1
        assert called[0].agent_id == child.id
        assert called[0].parent_agent_id == root.id
        assert called[0].task_id == "t1"
        assert called[0].span_id and called[0].span_id == results[0].span_id

    async def test_span_ids_are_unique(self, collector):
        agent, _ = make_root([tool_call("fake", {"value": "1"}), tool_call("fake", {"value": "2"}), text("done")] + [text("ok")] * 3)
        await agent.run(AgentContext(task="t", metadata={"run_context": RunContext(run_id="t1")}))
        events = [e for e in _events(collector, EventType.TOOL_CALLED)]
        llm = [e for e in collector.read_events("t1") if e.event_type is EventType.LLM_CALL]
        spans = [e.span_id for e in events + llm]
        assert len(spans) == len(set(spans)) >= 5


class TestLLMCallEvents:
    async def test_usage_recorded(self, collector):
        agent, _ = make_root([text("hi", usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120})])
        run = RunContext(run_id="t1", prices={"m": (0.01, 0.03)})
        await agent.run(AgentContext(task="t", metadata={"run_context": run}))

        [event] = _events(collector, EventType.LLM_CALL)
        assert event.agent_id == agent.id
        assert event.span_id
        assert event.success is True
        meta = event.metadata
        assert meta["model"] == "m"
        assert meta["input_tokens"] == 100 and meta["output_tokens"] == 20
        assert meta["cost"] == pytest.approx(0.0016)
        assert meta["cost_known"] is True
        assert meta["duration"] is not None
        assert "messages" not in meta

    async def test_unknown_price(self, collector):
        agent, _ = make_root([text("hi")])
        await agent.run(AgentContext(task="t", metadata={"run_context": RunContext(run_id="t1")}))
        [event] = _events(collector, EventType.LLM_CALL)
        assert event.metadata["cost"] is None
        assert event.metadata["cost_known"] is False

    async def test_failed_call(self, collector):
        agent, _ = make_root([RuntimeError("401 unauthorized")])
        await agent.run(AgentContext(task="t", metadata={"run_context": RunContext(run_id="t1")}))
        [event] = _events(collector, EventType.LLM_CALL)
        assert event.success is False
        assert event.metadata["error_type"] == "auth_error"


class TestAuditEvents:
    async def test_path_audit_emitted(self, collector, tmp_path):
        outside = tmp_path / "outside.txt"
        outside.write_text("x", encoding="utf-8")
        from fractalclaw.tools.builtin import ReadTool

        workspace = tmp_path / "ws"
        workspace.mkdir()
        agent, _ = make_root([tool_call("read", {"file_path": str(outside)}), text("done")] + [text("ok")] * 3, tools=[ReadTool()])
        agent._tools._workspace_path = str(workspace)
        await agent.run(AgentContext(task="t", metadata={"run_context": RunContext(run_id="t1")}))

        audits = _events(collector, EventType.AUDIT)
        assert [a.metadata["kind"] for a in audits] == ["path_outside_workspace"]
        assert audits[0].agent_id == agent.id
        assert audits[0].tool_name == "read"


# ---- 内容存储与脱敏（任务 5.3）


class TestContentStore:
    async def test_secret_not_stored_in_plaintext(self, collector, tmp_path, monkeypatch):
        secret = "sk-content-secret-0123456789"
        monkeypatch.setenv("TEST_API_KEY", secret)
        tool = make_fake_tool("fake", output=f"token is {secret}")
        agent, _ = make_root([tool_call("fake", {"value": "1"}), text("done")] + [text("ok")] * 3, tools=[tool])
        trace_dir = tmp_path / ".monitor" / "t1"
        run = RunContext(run_id="t1", trace_dir=str(trace_dir))

        await agent.run(AgentContext(task="t", metadata={"run_context": run}))

        files = list((trace_dir / "content").glob("*.json"))
        assert files
        for f in files:
            assert secret not in f.read_text(encoding="utf-8")

        events = collector.read_events("t1") if collector.stop() is None else []
        tool_result = next(e for e in events if e.event_type is EventType.TOOL_RESULT)
        stored = json.loads((tmp_path / ".monitor" / tool_result.content_ref).read_text(encoding="utf-8"))
        assert stored["kind"] == "tool_call"
        assert stored["arguments"] == {"value": "1"}
        assert "***REDACTED***" in stored["output"]

        llm = [e for e in events if e.event_type is EventType.LLM_CALL]
        assert all(e.content_ref for e in llm)
        first = json.loads((tmp_path / ".monitor" / llm[0].content_ref).read_text(encoding="utf-8"))
        assert first["kind"] == "llm_call"
        assert first["messages"] and "response" in first

    async def test_disabled_store_writes_nothing(self, collector, tmp_path):
        agent, _ = make_root([tool_call("fake", {"value": "1"}), text("done")] + [text("ok")] * 3)
        trace_dir = tmp_path / ".monitor" / "t1"
        run = RunContext(run_id="t1", trace_dir=str(trace_dir), store_content=False)

        await agent.run(AgentContext(task="t", metadata={"run_context": run}))

        assert not (trace_dir / "content").exists()
        llm = _events(collector, EventType.LLM_CALL)
        assert llm and all(e.content_ref is None for e in llm)
        assert run.ledger.totals().calls == len(llm)

    async def test_no_trace_dir_writes_nothing(self, collector, tmp_path):
        agent, _ = make_root([text("done")])
        await agent.run(AgentContext(task="t", metadata={"run_context": RunContext(run_id="t1")}))
        [event] = _events(collector, EventType.LLM_CALL)
        assert event.content_ref is None

    async def test_scheduler_sets_trace_dir(self, tmp_path):
        from tests.test_run_lifecycle import _scheduler

        agent, _ = make_root([tool_call("fake", {"value": "1"}), text("done")] + [text("ok")] * 3)
        scheduler, task_id = _scheduler(tmp_path, agent)
        await scheduler.execute_task(task_id)
        assert list((tmp_path / ".monitor" / task_id / "content").glob("*.json"))

    async def test_scheduler_respects_store_content_false(self, tmp_path):
        from tests.test_run_lifecycle import _scheduler

        agent, _ = make_root([text("done")])
        scheduler, task_id = _scheduler(tmp_path, agent, trace={"store_content": False})
        await scheduler.execute_task(task_id)
        assert not (tmp_path / ".monitor" / task_id / "content").exists()


# ---- 配置快照与运行结束事件（任务 5.4）


class TestSnapshotAndRunFinished:
    async def test_config_snapshot(self, tmp_path, monkeypatch):
        from tests.test_run_lifecycle import _scheduler

        secret = "sk-snapshot-secret-0123456789"
        monkeypatch.setenv("OPENAI_API_KEY", secret)
        agent, _ = make_root([text("done")])
        agent.llm.config.api_key = "literal-key-not-in-env-123"
        scheduler, task_id = _scheduler(
            tmp_path, agent,
            settings={"llm": {"api_key": secret, "model": "m"}, "behavior": {"max_iterations": 5}},
            budget={"max_tokens": 5000},
        )
        await scheduler.execute_task(task_id)

        snapshot_file = tmp_path / ".monitor" / task_id / "config_snapshot.json"
        raw = snapshot_file.read_text(encoding="utf-8")
        snapshot = json.loads(raw)
        assert snapshot["model"] == "m"
        assert snapshot["llm"]["model"] == "m"
        assert snapshot["limits"]["max_tokens"] == 5000
        assert snapshot["settings"]["behavior"]["max_iterations"] == 5
        assert snapshot["root_agent"]["name"] == agent.config.name
        assert secret not in raw
        assert "literal-key-not-in-env-123" not in raw

    async def test_run_finished_is_last_event(self, tmp_path):
        from tests.test_run_lifecycle import _scheduler

        agent, _ = make_root([text("done", usage={"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10})])
        scheduler, task_id = _scheduler(tmp_path, agent)
        await scheduler.execute_task(task_id)

        events = EventCollector(tmp_path).read_events(task_id)
        last = events[-1]
        assert last.event_type is EventType.RUN_FINISHED
        assert last.task_id == task_id
        assert last.metadata["run_status"] == "completed"
        assert last.metadata["totals"]["calls"] == 1
        assert last.metadata["totals"]["input_tokens"] == 7

    async def test_run_finished_on_exception(self, tmp_path):
        from tests.test_run_lifecycle import _scheduler

        agent, _ = make_root([text("done")])

        async def broken_run(context):
            raise RuntimeError("scheduler-level failure")

        agent.run = broken_run
        scheduler, task_id = _scheduler(tmp_path, agent)
        with pytest.raises(RuntimeError):
            await scheduler.execute_task(task_id)

        events = EventCollector(tmp_path).read_events(task_id)
        assert events[-1].event_type is EventType.RUN_FINISHED
        assert events[-1].metadata["run_status"] == "failed"


# ---- 追踪写入失败时标明不完整（任务 5.5）


class TestTraceIncomplete:
    def test_collector_counts_failures(self, tmp_path):
        collector = EventCollector(tmp_path)
        collector.set_task("t1")
        collector._event_file = tmp_path  # 目录无法以追加方式打开
        collector.add_callback(lambda e: (_ for _ in ()).throw(RuntimeError("callback broke")))
        collector.emit(FractalEvent(event_type=EventType.AUDIT))
        assert collector.write_failures == 1
        assert collector.callback_failures == 1
        assert collector.failures == 2

    async def test_run_continues_and_result_marks_incomplete(self, tmp_path, monkeypatch):
        from tests.test_run_lifecycle import _scheduler

        def broken_flush(self):
            self._buffer.clear()
            self.write_failures += 1

        monkeypatch.setattr(EventCollector, "_flush_sync", broken_flush)
        agent, _ = make_root([text("done")])
        scheduler, task_id = _scheduler(tmp_path, agent)

        result = await scheduler.execute_task(task_id)

        assert result.metadata["run_status"] == "completed"
        assert result.metadata["trace_incomplete"] is True
        assert result.metadata["trace_failures"] >= 1

    async def test_complete_trace_is_not_marked(self, tmp_path):
        from tests.test_run_lifecycle import _scheduler

        agent, _ = make_root([text("done")])
        scheduler, task_id = _scheduler(tmp_path, agent)
        result = await scheduler.execute_task(task_id)
        assert result.metadata.get("trace_incomplete") in (None, False)


class TestNodeFinished:
    async def test_failed_node_records_termination_reason(self, collector):
        run = RunContext(run_id="t1")
        root, _ = make_root([text("unused")], name="Root")
        child, _ = make_root([tool_call("no_such_tool", {}) for _ in range(30)], name="Child")
        root.add_child(child)

        result = await child.run(AgentContext(task="c", parent_id=root.id, depth=1, metadata={"run_context": run}))

        assert not result.success
        [finished] = _events(collector, EventType.NODE_FINISHED)
        assert finished.agent_id == child.id
        assert finished.parent_agent_id == root.id
        assert finished.task_id == "t1"
        assert finished.success is False
        assert finished.metadata["termination_reason"] == "tool_error_limit"
        assert "no_such_tool" in finished.metadata["error"]
        assert finished.metadata["run_status"] == "failed"

    async def test_stopped_node_records_stop(self, collector):
        from fractalclaw.common.run_context import BudgetLimits

        run = RunContext(run_id="t1", limits=BudgetLimits(max_tokens=10))
        usage = {"prompt_tokens": 50, "completion_tokens": 5, "total_tokens": 55}
        agent, _ = make_root([tool_call("fake", {"value": "1"}, usage=usage)] * 5, name="Root")

        await agent.run(AgentContext(task="c", metadata={"run_context": run}))

        [finished] = _events(collector, EventType.NODE_FINISHED)
        assert finished.metadata["run_status"] == "budget_exceeded"
        assert finished.metadata["termination_reason"] == "budget_exceeded"


class TestPreRunEvents:
    async def test_generation_fallback_goes_to_new_task(self, tmp_path):
        # 上一个任务的收集器仍是全局收集器；新任务在调度器建立追踪之前生成配置
        from fractalclaw.agent.config_generator import AgentConfigGenerator
        from fractalclaw.monitor.events import open_task_trace

        old = EventCollector(workspace_root=tmp_path)
        old.set_task("old")
        set_event_collector(old)

        collector = open_task_trace(tmp_path, "new")
        generator = AgentConfigGenerator(config_dir=tmp_path / "agents")
        await generator._analyze_requirement_with_llm("写一个计算器")
        collector.stop()

        monitor = tmp_path / ".monitor"
        assert not (monitor / "old_events.jsonl").exists()
        events = [json.loads(line) for line in (monitor / "new_events.jsonl").read_text(encoding="utf-8").splitlines()]
        fallbacks = [e for e in events if e["event_type"] == "fallback"]
        assert fallbacks and fallbacks[0]["metadata"]["fallback"] == "config_generation_fallback"
        assert fallbacks[0]["task_id"] == "new"

    def test_main_opens_task_trace_before_generation(self):
        import inspect

        from fractalclaw.entry import main

        source = inspect.getsource(main)
        assert source.index("open_task_trace(") < source.index("await self._generate_root_agent(")


# ---- v2 路径的事件与模型调用的角色、档位（planner-executor-path 任务 3.1）


class TestV2Events:
    V2_TYPES = [
        "plan_validated",
        "task_verified",
        "repair_escalated",
        "generic_executor_used",
        "protocol_violation",
    ]

    def test_new_types_round_trip(self, tmp_path):
        c = EventCollector(tmp_path)
        c.set_task("t1")
        for name in self.V2_TYPES:
            c.emit(FractalEvent(event_type=EventType(name), task_id="t1", metadata={"k": name}))
        c.stop()
        assert [e.event_type.value for e in c.read_events("t1")] == self.V2_TYPES

    def test_plan_validation_failed_fallback_code(self):
        assert FALLBACK_PLAN_VALIDATION_FAILED == "plan_validation_failed"

    async def test_llm_call_carries_harness_labels(self, collector):
        agent, _ = make_root([text("hi")])
        agent.llm.set_harness_labels(role="executor", tier="small")
        await agent.run(AgentContext(task="t", metadata={"run_context": RunContext(run_id="t1")}))
        events = _events(collector, EventType.LLM_CALL)
        assert events and all(e.metadata["harness_role"] == "executor" for e in events)
        assert all(e.metadata["harness_tier"] == "small" for e in events)

    async def test_llm_call_without_labels_unchanged(self, collector):
        agent, _ = make_root([text("hi")])
        await agent.run(AgentContext(task="t", metadata={"run_context": RunContext(run_id="t1")}))
        [event] = _events(collector, EventType.LLM_CALL)
        assert "harness_role" not in event.metadata
        assert "harness_tier" not in event.metadata
