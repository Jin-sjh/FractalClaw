"""执行追踪（execution-trace 规格）。"""

import json

from fractalclaw.monitor.events import EventCollector, EventType, FractalEvent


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
