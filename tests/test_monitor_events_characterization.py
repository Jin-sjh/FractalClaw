"""特征测试：monitor 事件模型与采集器的现有行为。

这些测试记录的是当前代码的实际行为，用来作为基线。
若以后的改动让它们失败，先判断是否为有意的行为变化，再决定改代码还是改测试。
"""

from __future__ import annotations

import json

from fractalclaw.monitor.events import EventCollector, EventType, FractalEvent


class TestFractalEventSerialization:
    def test_to_dict_uses_enum_value_for_event_type(self):
        event = FractalEvent(event_type=EventType.TASK_STARTED, task_id="t1")

        data = event.to_dict()

        assert data["event_type"] == "task_started"
        assert data["task_id"] == "t1"

    def test_default_fields(self):
        event = FractalEvent(event_type=EventType.TOOL_CALLED)

        assert event.depth == 0
        assert event.branch_path == "root"
        assert event.message == ""
        assert event.metadata == {}
        assert event.event_id.startswith("evt_")
        assert event.timestamp  # ISO 格式字符串，非空

    def test_to_jsonl_is_one_json_line_with_trailing_newline(self):
        event = FractalEvent(
            event_type=EventType.AGENT_SPAWNED,
            message="中文消息",
            metadata={"k": "v"},
        )

        line = event.to_jsonl()

        assert line.endswith("\n")
        assert line.count("\n") == 1
        parsed = json.loads(line)
        assert parsed["event_type"] == "agent_spawned"
        assert parsed["message"] == "中文消息"  # ensure_ascii=False，中文不转义
        assert parsed["metadata"] == {"k": "v"}


class TestEventCollectorPersistence:
    def test_set_task_creates_monitor_dir_and_event_file(self, tmp_path):
        collector = EventCollector(workspace_root=tmp_path)

        collector.set_task("task_a")

        assert (tmp_path / ".monitor").is_dir()
        assert collector._event_file == tmp_path / ".monitor" / "task_a_events.jsonl"

    def test_emit_writes_immediately_with_default_buffer_size(self, tmp_path):
        collector = EventCollector(workspace_root=tmp_path)  # buffer_size 默认 1
        collector.set_task("task_b")

        collector.emit(FractalEvent(event_type=EventType.TASK_STARTED, task_id="task_b"))

        lines = collector._event_file.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 1
        assert json.loads(lines[0])["event_type"] == "task_started"

    def test_read_events_round_trip(self, tmp_path):
        collector = EventCollector(workspace_root=tmp_path)
        collector.set_task("task_c")
        collector.emit(FractalEvent(event_type=EventType.TASK_STARTED, task_id="task_c"))
        collector.emit(FractalEvent(event_type=EventType.TASK_COMPLETED, task_id="task_c"))

        events = collector.read_events()

        assert [e.event_type for e in events] == [
            EventType.TASK_STARTED,
            EventType.TASK_COMPLETED,
        ]

    def test_read_events_by_task_id_reads_other_file(self, tmp_path):
        collector = EventCollector(workspace_root=tmp_path)
        collector.set_task("task_d")
        collector.emit(FractalEvent(event_type=EventType.TOOL_CALLED))

        assert len(collector.read_events("task_d")) == 1
        assert collector.read_events("missing_task") == []

    def test_read_events_skips_malformed_lines_and_keeps_reading(self, tmp_path):
        # I-004：缺少 event_type 的行、不是 JSON 对象的行只跳过这一行
        collector = EventCollector(workspace_root=tmp_path)
        collector.set_task("task_g")
        collector.emit(FractalEvent(event_type=EventType.TASK_STARTED, task_id="task_g"))
        with collector._event_file.open("a", encoding="utf-8") as f:
            bad_lines = [
                '{"task_id": "task_g"}',  # 缺少 event_type
                "[1, 2]",  # 不是对象
                '"text"',
                "not json",
                '{"event_type": "no_such_type"}',
            ]
            f.write("\n".join(bad_lines) + "\n")
        collector.emit(FractalEvent(event_type=EventType.TASK_COMPLETED, task_id="task_g"))

        events = collector.read_events()

        assert [e.event_type for e in events] == [
            EventType.TASK_STARTED,
            EventType.TASK_COMPLETED,
        ]

    def test_read_events_without_file_returns_empty(self, tmp_path):
        collector = EventCollector(workspace_root=tmp_path)

        assert collector.read_events() == []

    def test_buffer_is_flushed_only_when_threshold_reached(self, tmp_path):
        collector = EventCollector(workspace_root=tmp_path, buffer_size=3)
        collector.set_task("task_e")

        collector.emit(FractalEvent(event_type=EventType.TOOL_CALLED))
        collector.emit(FractalEvent(event_type=EventType.TOOL_RESULT))

        assert not collector._event_file.exists()  # 未达阈值，尚未写盘

        collector.emit(FractalEvent(event_type=EventType.TOOL_RESULT))

        assert len(collector._event_file.read_text(encoding="utf-8").splitlines()) == 3

    def test_stop_flushes_remaining_buffer(self, tmp_path):
        collector = EventCollector(workspace_root=tmp_path, buffer_size=10)
        collector.set_task("task_f")
        collector.emit(FractalEvent(event_type=EventType.WAVE_STARTED))

        collector.stop()

        assert collector._shutdown is True
        assert len(collector._event_file.read_text(encoding="utf-8").splitlines()) == 1

    def test_emit_without_task_does_not_write_anything(self, tmp_path):
        collector = EventCollector(workspace_root=tmp_path)

        collector.emit(FractalEvent(event_type=EventType.TASK_FAILED))

        assert collector._event_file is None
        assert not (tmp_path / ".monitor").exists()


class TestEventCollectorCallbacks:
    def test_callbacks_receive_every_event(self, tmp_path):
        collector = EventCollector(workspace_root=tmp_path)
        received: list[FractalEvent] = []
        collector.add_callback(received.append)

        collector.emit(FractalEvent(event_type=EventType.TASK_STARTED))
        collector.emit(FractalEvent(event_type=EventType.TASK_COMPLETED))

        assert [e.event_type for e in received] == [
            EventType.TASK_STARTED,
            EventType.TASK_COMPLETED,
        ]

    def test_failing_callback_does_not_stop_emit(self, tmp_path):
        collector = EventCollector(workspace_root=tmp_path)
        received: list[FractalEvent] = []

        def broken(_event):
            raise RuntimeError("boom")

        collector.add_callback(broken)
        collector.add_callback(received.append)

        collector.emit(FractalEvent(event_type=EventType.TOOL_CALLED))

        assert len(received) == 1  # 异常被吞掉，后面的回调仍然执行
