"""单个节点的工具循环（agent-loop 规格）。"""

from fractalclaw.agent.base import AgentConfig, AgentContext, AgentRole, BaseAgent, PlanResult
from fractalclaw.llm.engine import LLMConfig, LLMEngine, MessageRole
from fractalclaw.memory.manager import MemoryManager
from fractalclaw.memory.models import MemoryConfig
from fractalclaw.tools.base import ToolParameters, ToolResult
from fractalclaw.tools.manager import ToolManager
from pydantic import Field

from tests.fakes import ScriptedProvider, make_fake_tool, text, tool_call

TASK = "UNIQUE-TASK-TEXT-42"


def make_agent(script, tools=None, **config_kwargs):
    provider = ScriptedProvider(script)
    engine = LLMEngine(LLMConfig(model="m", stream=False, max_retries=0), provider=provider)
    tool_manager = ToolManager()
    for tool in tools if tools is not None else [make_fake_tool("fake", output="fake-output")]:
        tool_manager.register_tool(tool)
    memory = MemoryManager(
        MemoryConfig(enable_persistence=False, enable_session_save=False, enable_daily_log=False)
    )
    config_kwargs.setdefault("max_iterations", 10)
    config_kwargs.setdefault("enable_reflection", False)
    config = AgentConfig(name="LoopAgent", role=AgentRole.WORKER, **config_kwargs)
    agent = BaseAgent(config, llm_engine=engine, memory_manager=memory, tool_manager=tool_manager)
    return agent, provider


async def execute_self(agent, steps=None):
    plan = PlanResult(self_execution_steps=list(steps or []))
    return await agent._execute_self(plan, AgentContext(task=TASK), [])


def user_messages(agent):
    return [m for m in agent.llm.get_context() if m.role == MessageRole.USER]


class TestMainLoop:
    async def test_three_tool_rounds_then_answer(self):
        tool = make_fake_tool("fake", output="fake-output")
        agent, provider = make_agent(
            [tool_call("fake", {"value": "1"}), tool_call("fake", {"value": "2"}),
             tool_call("fake", {"value": "3"}), text("final answer")],
            tools=[tool],
        )

        result = await execute_self(agent)

        assert len(tool.calls) == 3
        assert provider.call_count == 4
        assert result.output == "final answer"
        assert result.success
        assert result.metadata["termination_reason"] == "answered"

    async def test_task_text_sent_once(self):
        agent, _ = make_agent([tool_call("fake", {}), tool_call("fake", {}), tool_call("fake", {}), text("done")])
        await execute_self(agent)
        assert sum(TASK in m.content for m in user_messages(agent)) == 1
        assert len(user_messages(agent)) == 1

    async def test_tool_output_text_is_fed_back(self):
        agent, provider = make_agent([tool_call("fake", {}), text("done")])
        await execute_self(agent)
        tool_messages = [m for m in provider.calls[1] if m.role == MessageRole.TOOL]
        assert tool_messages[0].content == "fake-output"
        assert "ToolResult(" not in tool_messages[0].content

    async def test_max_iterations(self):
        agent, provider = make_agent([tool_call("fake", {"value": str(i)}) for i in range(5)], max_iterations=3)
        result = await execute_self(agent)
        assert provider.call_count == 3
        assert result.metadata["termination_reason"] == "max_iterations"

    async def test_empty_final_text_falls_back_to_tool_output(self):
        agent, _ = make_agent([tool_call("fake", {}), text("")])
        result = await execute_self(agent)
        assert result.output == "[fake] fake-output"
        assert result.metadata["output_fallback"] is True

    async def test_normal_output_not_marked_fallback(self):
        agent, _ = make_agent([text("plain")])
        result = await execute_self(agent)
        assert result.output == "plain"
        assert result.metadata.get("output_fallback") is False


class TestStepLoop:
    async def test_tool_rounds_within_a_step(self):
        tool = make_fake_tool("fake", output="fake-output")
        agent, provider = make_agent(
            [tool_call("fake", {"value": "1"}), tool_call("fake", {"value": "2"}),
             text("step one done"), text("step two done")],
            tools=[tool],
        )

        result = await execute_self(agent, steps=["first step", "second step"])

        assert len(tool.calls) == 2
        assert provider.call_count == 4
        assert result.output == "step two done"

    async def test_each_step_prompt_sent_once(self):
        agent, _ = make_agent(
            [tool_call("fake", {}), tool_call("fake", {}), text("one"), text("two")]
        )
        await execute_self(agent, steps=["first step", "second step"])
        prompts = [m.content for m in user_messages(agent)]
        assert len(prompts) == 2
        assert "first step" in prompts[0]
        assert "second step" in prompts[1]

    async def test_iteration_limit_stops_remaining_steps(self):
        # I-006：迭代次数在第 1 步用完后，后面的步骤不再调用模型，
        # 否则第 2 步回复里的工具调用不会执行，第 3 步的请求带着没有结果的工具调用，提供方返回 400
        tool = make_fake_tool("fake", output="fake-output")
        agent, provider = make_agent(
            [tool_call("fake", {"value": str(i)}) for i in range(3)] + [text("never")],
            tools=[tool],
            max_iterations=2,
        )

        result = await execute_self(agent, steps=["first step", "second step", "third step"])

        for request in provider.calls:
            assert_no_unanswered_tool_calls(request)
        assert provider.call_count == 2
        assert len(tool.calls) == 2
        assert [m.content for m in user_messages(agent) if "second step" in m.content] == []
        assert result.metadata["termination_reason"] == "max_iterations"


def assert_no_unanswered_tool_calls(messages):
    """每条带工具调用的助手消息后面，都紧跟着回应其全部调用的工具消息。"""
    for i, message in enumerate(messages):
        if message.role != MessageRole.ASSISTANT or not message.tool_calls:
            continue
        expected = {tc["id"] for tc in message.tool_calls}
        answered = set()
        for following in messages[i + 1:]:
            if following.role != MessageRole.TOOL:
                break
            answered.add(following.tool_call_id)
        assert expected <= answered, f"第 {i} 条消息的工具调用 {expected - answered} 没有工具结果"


class TestWorkflowLoop:
    async def test_tool_rounds_within_a_workflow_step(self):
        from fractalclaw.agent.loader import WorkflowConfig, WorkflowStep

        tool = make_fake_tool("fake", output="fake-output")
        workflow = WorkflowConfig(
            name="wf",
            steps=[WorkflowStep(step=1, name="only", description="d", action="a")],
        )
        agent, provider = make_agent(
            [tool_call("fake", {"value": "1"}), tool_call("fake", {"value": "2"}), text("workflow done")],
            tools=[tool],
            workflow=workflow,
        )

        result = await agent._run_workflow(AgentContext(task=TASK), [])

        assert len(tool.calls) == 2
        assert provider.call_count == 3
        assert len(user_messages(agent)) == 1
        assert result.output == "workflow done"

    @staticmethod
    def _workflow(n):
        from fractalclaw.agent.loader import WorkflowConfig, WorkflowStep

        return WorkflowConfig(
            name="wf",
            steps=[WorkflowStep(step=i, name=f"s{i}", description="d", action="a") for i in range(1, n + 1)],
        )

    async def test_call_error_limit_ends_workflow(self):
        # 连续三轮调用不存在的工具：节点失败并记下终止原因，后面的步骤不再执行
        script = [tool_call("no_such_tool", {}) for _ in range(3)] + [text("step 2 output")]
        agent, provider = make_agent(script, workflow=self._workflow(2))

        result = await agent._run_workflow(AgentContext(task=TASK), [])

        assert not result.success
        assert result.metadata["termination_reason"] == "tool_error_limit"
        assert result.error
        assert provider.call_count == 3

    async def test_idle_limit_ends_workflow(self):
        script = [tool_call("fake", {"value": "same"}) for _ in range(3)] + [text("never")]
        agent, provider = make_agent(script, workflow=self._workflow(1))

        result = await agent._run_workflow(AgentContext(task=TASK), [])

        assert not result.success
        assert result.metadata["termination_reason"] == "idle"
        assert provider.call_count == 3

    async def test_workflow_steps_send_tool_definitions(self):
        # I-002：工作流的每次模型调用（含续接轮次）都带上工具定义
        agent, provider = make_agent(
            [tool_call("fake", {"value": "1"}), text("step 1"), text("step 2")],
            workflow=self._workflow(2),
        )

        await agent._run_workflow(AgentContext(task=TASK), [])

        assert provider.call_count == 3
        for tools in provider.tools_seen:
            assert tools and [t["function"]["name"] for t in tools] == ["fake"]

    async def test_workflow_without_tools_sends_none(self):
        agent, provider = make_agent([text("only")], tools=[], workflow=self._workflow(1))

        await agent._run_workflow(AgentContext(task=TASK), [])

        assert provider.tools_seen == [None]

    async def test_answered_workflow_records_reason(self):
        agent, _ = make_agent([text("one"), text("two")], workflow=self._workflow(2))

        result = await agent._run_workflow(AgentContext(task=TASK), [])

        assert result.success
        assert result.metadata["termination_reason"] == "answered"


class RequiredParams(ToolParameters):
    path: str = Field(description="必填路径")


class TestToolCallErrors:
    async def test_unknown_tool_is_reported_to_model(self):
        agent, provider = make_agent([tool_call("no_such_tool", {}), text("recovered")])

        result = await execute_self(agent)

        feedback = [m for m in provider.calls[1] if m.role == MessageRole.TOOL][0].content
        assert "no_such_tool" in feedback
        assert "fake" in feedback
        assert result.output == "recovered"

    async def test_invalid_arguments_report_field(self):
        tool = make_fake_tool("needs_path", parameters_model=RequiredParams)
        agent, provider = make_agent([tool_call("needs_path", {}), text("recovered")], tools=[tool])

        await execute_self(agent)

        feedback = [m for m in provider.calls[1] if m.role == MessageRole.TOOL][0].content
        assert "path" in feedback
        assert tool.calls == []

    async def test_unparseable_json_is_not_executed(self):
        tool = make_fake_tool("fake")
        agent, provider = make_agent([tool_call("fake", "{not json"), text("recovered")], tools=[tool])

        await execute_self(agent)

        feedback = [m for m in provider.calls[1] if m.role == MessageRole.TOOL][0].content
        assert "JSON" in feedback
        assert "{not json" in feedback
        assert tool.calls == []

    async def test_tool_exception_is_reported(self):
        tool = make_fake_tool("boom", raises=RuntimeError("kaboom"))
        agent, provider = make_agent([tool_call("boom", {}), text("recovered")], tools=[tool])

        await execute_self(agent)

        feedback = [m for m in provider.calls[1] if m.role == MessageRole.TOOL][0].content
        assert "kaboom" in feedback

    async def test_corrected_call_error_does_not_fail_node(self):
        agent, _ = make_agent([tool_call("no_such_tool", {}), tool_call("fake", {}), text("done")])
        result = await execute_self(agent)
        assert result.success

    async def test_tool_error_result_still_fails_node(self):
        tool = make_fake_tool("bad", result=ToolResult.error("bad", "it broke"))
        agent, _ = make_agent([tool_call("bad", {}), text("done")], tools=[tool])
        result = await execute_self(agent)
        assert not result.success


class TestLoopLimits:
    async def test_three_rounds_of_call_errors_end_node(self):
        agent, provider = make_agent([tool_call("no_such_tool", {}) for _ in range(5)])
        result = await execute_self(agent)
        assert provider.call_count == 3
        assert not result.success
        assert result.metadata["termination_reason"] == "tool_error_limit"
        assert "调用错误次数用尽" in result.error

    async def test_correct_call_resets_error_count(self):
        agent, _ = make_agent([
            tool_call("no_such_tool", {}), tool_call("no_such_tool", {}),
            tool_call("fake", {}), tool_call("no_such_tool", {}), text("done"),
        ])
        result = await execute_self(agent)
        assert result.success
        assert result.metadata["termination_reason"] == "answered"

    async def test_repeated_identical_calls_are_idle(self):
        agent, provider = make_agent([tool_call("fake", {"value": "same"}) for _ in range(5)])
        result = await execute_self(agent)
        assert provider.call_count == 3
        assert not result.success
        assert result.metadata["termination_reason"] == "idle"

    async def test_different_arguments_are_not_idle(self):
        agent, _ = make_agent(
            [tool_call("fake", {"value": str(i)}) for i in range(3)] + [text("done")]
        )
        result = await execute_self(agent)
        assert result.metadata["termination_reason"] == "answered"

    async def test_limits_are_configurable(self):
        agent, provider = make_agent(
            [tool_call("fake", {"value": "same"}) for _ in range(5)], idle_repeat_rounds=2
        )
        result = await execute_self(agent)
        assert provider.call_count == 2
        assert result.metadata["termination_reason"] == "idle"

        agent, provider = make_agent(
            [tool_call("no_such_tool", {}) for _ in range(5)], max_tool_error_rounds=1
        )
        result = await execute_self(agent)
        assert provider.call_count == 1
        assert result.metadata["termination_reason"] == "tool_error_limit"

    async def test_limit_stops_following_steps(self):
        agent, provider = make_agent(
            [tool_call("fake", {"value": "same"}) for _ in range(3)] + [text("never")]
        )
        result = await execute_self(agent, steps=["first", "second"])
        assert provider.call_count == 3
        assert result.metadata["termination_reason"] == "idle"


def test_factory_reads_limits_from_behavior(tmp_path):
    from fractalclaw.agent.factory import AgentFactory
    from fractalclaw.agent.loader import AgentConfigData

    factory = AgentFactory(tmp_path)
    data = AgentConfigData(
        name="x", description="d", role="worker",
        behavior={"max_tool_error_rounds": 5, "idle_repeat_rounds": 4},
    )
    agent = factory._build_agent(data)
    assert agent.config.max_tool_error_rounds == 5
    assert agent.config.idle_repeat_rounds == 4


def test_default_limits_are_three():
    config = AgentConfig()
    assert config.max_tool_error_rounds == 3
    assert config.idle_repeat_rounds == 3


class TestIterationLimitIsFailure:
    """agent-loop：用完迭代次数可以判为未完成（I-007）。"""

    async def test_flag_on_reports_failure(self):
        agent, provider = make_agent(
            [tool_call("fake", {"value": str(i)}) for i in range(5)],
            max_iterations=2,
            iteration_limit_is_failure=True,
        )
        result = await execute_self(agent)
        assert provider.call_count == 2
        assert result.success is False
        assert "达到迭代上限" in (result.error or "")
        assert result.metadata["termination_reason"] == "max_iterations"

    async def test_flag_off_keeps_current_behavior(self):
        agent, provider = make_agent(
            [tool_call("fake", {"value": str(i)}) for i in range(5)],
            max_iterations=2,
        )
        result = await execute_self(agent)
        assert provider.call_count == 2
        assert result.success is True
        assert result.metadata["termination_reason"] == "max_iterations"

    async def test_flag_on_does_not_affect_answered(self):
        agent, _ = make_agent(
            [tool_call("fake", {}), text("done")], iteration_limit_is_failure=True
        )
        result = await execute_self(agent)
        assert result.success is True
        assert result.error is None

    def test_flag_defaults_off(self):
        assert AgentConfig().iteration_limit_is_failure is False
