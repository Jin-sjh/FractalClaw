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
