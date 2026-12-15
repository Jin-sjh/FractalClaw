"""Agent factory and runtime composition helpers."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

import yaml

from fractalclaw.llm import LLMConfig, ModelSelector, SelectionResult, SmartModelSelector, TaskProfile
from fractalclaw.memory import MemoryConfig
from fractalclaw.plan import PlanConfig
from fractalclaw.tools import ToolConfig
from fractalclaw.agent.harness_config import HarnessConfig
from fractalclaw.common.governance import (
    Authorization,
    GovernanceConfig,
    SecurityConfig,
    check_subset,
)
from fractalclaw.tools.base import BaseTool
from fractalclaw.tools.builtin import get_builtin_tools
from fractalclaw.monitor.events import FALLBACK_UNKNOWN_TOOL_SKIPPED, emit_fallback
from fractalclaw.staging.config import StagingConfig
from fractalclaw.staging.index_view import BUILTIN_TYPE_IDS, IndexItem, build_index, one_line
from fractalclaw.staging.runtime import (
    SOURCE_GENERATED,
    StagingError,
    check_builtin_tools,
    stage_generated,
    type_hash,
)
from fractalclaw.staging.review import DEFAULT_ALLOWLIST as DEFAULT_STAGED_ALLOWLIST
from fractalclaw.staging.review import DEFAULT_COMMAND_LEVEL as DEFAULT_STAGED_COMMAND_LEVEL
from fractalclaw.staging.store import StagingStore

from .base import Agent, AgentConfig, AgentProfile, AgentRole, BaseAgent, SubAgentRequirement
from .loader import (
    AgentConfigData,
    ConfigLoader,
    GlobalSettings,
    WorkflowConfig,
    WorkflowStep,
)


@dataclass
class RuntimeChildArtifacts:
    agent: Agent
    config: dict[str, Any]
    config_path: Path
    model_selection: Optional[SelectionResult] = None
    # 来源（generated、builtin、promoted、staged）、类型哈希与暂存标识，写入 agent_spawned 事件
    source: str = "generated"
    type_hash: str = ""
    staged_id: Optional[str] = None


# 执行者一次要写完整个文件，思考模式的模型还要把思考 token 计入输出上限；
# 4096 时写文件的调用被截断（C2 试跑的 semver）
EXECUTOR_MIN_MAX_TOKENS = 16384

class AgentFactory:
    """Unified runtime entry for static, root, and dynamic child agents."""

    from fractalclaw.tools.definitions import (
        BUILTIN_TOOL_ALIASES,
        ROLE_DEFAULT_TOOLS,
        RUNTIME_TYPE_TOOLS,
    )

    BUILTIN_TOOL_ALIASES = BUILTIN_TOOL_ALIASES
    ROLE_DEFAULT_TOOLS: dict[AgentRole, list[str]] = {
        AgentRole.ROOT: ROLE_DEFAULT_TOOLS["root"],
        AgentRole.COORDINATOR: ROLE_DEFAULT_TOOLS["coordinator"],
        AgentRole.WORKER: ROLE_DEFAULT_TOOLS["worker"],
        AgentRole.SPECIALIST: ROLE_DEFAULT_TOOLS["specialist"],
    }
    RUNTIME_TYPE_TOOLS = RUNTIME_TYPE_TOOLS

    def __init__(
        self,
        config_dir: Path = None,
        llm_provider: Any = None,
        workspace_manager: Any = None,
        model_router: Any = None,
    ):
        self.loader = ConfigLoader(config_dir)
        self._agents: dict[str, Agent] = {}
        self._tool_handlers: dict[str, Callable] = {}
        self._llm_provider = llm_provider
        self._workspace_manager = workspace_manager
        self._model_selector = ModelSelector()
        self._smart_model_selector = SmartModelSelector(llm_provider=llm_provider)
        self._model_router = model_router
        self._cached_settings: Optional[GlobalSettings] = None

        models_path = self.loader.config_dir / "models.yaml"
        if models_path.exists():
            registry = self._model_selector.registry
            if not registry.list_all():
                registry.load_from_yaml(models_path)

    def _get_settings(self) -> GlobalSettings:
        """获取缓存的全局配置"""
        if self._cached_settings is None:
            self._cached_settings = self.loader.load_settings()
        return self._cached_settings

    def reload_settings(self) -> GlobalSettings:
        """强制重新加载全局配置"""
        self.loader.clear_cache()
        self._cached_settings = self.loader.load_settings()
        return self._cached_settings

    def register_tool_handler(self, name: str, handler: Callable) -> None:
        """Register a custom tool handler."""
        self._tool_handlers[name] = handler

    def set_llm_provider(self, provider: Any) -> None:
        self._llm_provider = provider
        self._smart_model_selector = SmartModelSelector(
            registry=self._model_selector.registry,
            llm_provider=provider,
        )

    def set_workspace_manager(self, workspace_manager: Any) -> None:
        self._workspace_manager = workspace_manager

    def create(self, agent_id: str) -> Agent:
        """Create an agent from a persisted YAML config."""
        if agent_id in self._agents:
            return self._agents[agent_id]

        config_data = self.loader.load(agent_id)
        agent = self._build_agent(config_data, cache_key=agent_id)

        if config_data.children:
            for child_id in config_data.children:
                child = self.create(child_id)
                agent.add_child(child)

        return agent

    def create_from_config(
        self,
        config: AgentConfig,
        tool_defs: Optional[list[dict[str, Any]]] = None,
        cache_key: Optional[str] = None,
    ) -> Agent:
        """Create an agent from an in-memory AgentConfig."""
        normalized_config = AgentConfig(
            name=config.name,
            description=config.description,
            role=config.role,
            llm_config=config.llm_config or self._build_llm_config({}),
            memory_config=config.memory_config or self._build_memory_config(),
            tool_config=config.tool_config or self._build_tool_config(),
            plan_config=config.plan_config or self._build_plan_config(),
            max_iterations=config.max_iterations,
            enable_planning=config.enable_planning,
            enable_reflection=config.enable_reflection,
            system_prompt=config.system_prompt,
            workflow=config.workflow,
            max_tool_error_rounds=config.max_tool_error_rounds,
            idle_repeat_rounds=config.idle_repeat_rounds,
            harness_config=config.harness_config or self._build_harness_config(),
            iteration_limit_is_failure=config.iteration_limit_is_failure,
        )
        agent = BaseAgent(normalized_config)
        return self._configure_agent(agent, tool_defs, cache_key=cache_key)

    def create_executor(
        self,
        agent_type: Any,
        model: Any,
        workspace: Path,
        *,
        root_config: AgentConfig,
        tier: str,
        parent_authorization: Optional[Authorization] = None,
    ) -> BaseAgent:
        """按类型定义构造 v2 执行者。

        不调用配置生成、不经模型选择：系统提示是类型模板，工具只有类型声明的工具，
        模型和提供方由调用方解析好传入（`orchestration.providers.ResolvedModel`）。
        """
        from dataclasses import replace

        base_llm = root_config.llm_config or self._build_llm_config({})
        plan_config = replace(root_config.plan_config or self._build_plan_config(), max_depth=0)
        config = AgentConfig(
            name=f"executor-{agent_type.id}",
            description=agent_type.description,
            role=AgentRole.WORKER,
            llm_config=replace(
                base_llm,
                model=model.api_model,
                response_format=None,
                max_tokens=max(base_llm.max_tokens, EXECUTOR_MIN_MAX_TOKENS),
            ),
            memory_config=root_config.memory_config or self._build_memory_config(),
            tool_config=root_config.tool_config or self._build_tool_config(),
            plan_config=plan_config,
            max_iterations=agent_type.max_iterations,
            enable_planning=False,
            enable_reflection=False,
            system_prompt=agent_type.prompt_template,
            harness_config=root_config.harness_config or self._build_harness_config(),
            iteration_limit_is_failure=True,
            harness_role="executor",
            harness_tier=tier,
        )
        agent = BaseAgent(config)
        self._configure_agent(agent, [{"name": name} for name in agent_type.tools])
        agent.llm.set_provider(model.provider)
        agent.llm.set_harness_labels(role="executor", tier=tier)
        agent.set_workspace(Path(workspace), None)
        # 授权在 set_workspace 之后用解析过的工作区构造；类型声明命令执行级别和白名单
        resolved = str(Path(workspace).resolve())
        authorization = Authorization(
            mode=self._build_governance_config().mode,
            readable=(resolved,),
            writable=(resolved,),
            command_level=agent_type.command_level,
            command_allowlist=agent_type.command_allowlist,
        )
        # I2：执行者的授权必须是父授权的子集；根节点没有授权对象时不检查
        if parent_authorization is not None:
            check_subset(authorization, parent_authorization)
        agent.tools.set_authorization(authorization)
        return agent

    def _build_agent(
        self,
        data: AgentConfigData,
        cache_key: Optional[str] = None,
    ) -> Agent:
        """Build an agent instance from loader config data."""
        behavior = data.behavior

        config = AgentConfig(
            name=data.name,
            description=data.description,
            role=AgentRole(data.role),
            max_iterations=behavior.get("max_iterations", 10),
            enable_planning=behavior.get("enable_planning", True),
            enable_reflection=behavior.get("enable_reflection", True),
            max_tool_error_rounds=behavior.get("max_tool_error_rounds", 3),
            idle_repeat_rounds=behavior.get("idle_repeat_rounds", 3),
            system_prompt=data.system_prompt,
            llm_config=self._build_llm_config(data.llm),
            memory_config=self._build_memory_config(),
            tool_config=self._build_tool_config(),
            plan_config=self._build_plan_config(),
            workflow=data.workflow,
            harness_config=self._build_harness_config(),
        )

        agent = BaseAgent(config)
        agent._max_replan_attempts = behavior.get("max_replan_attempts", 3)
        return self._configure_agent(agent, data.tools, cache_key=cache_key)

    def _configure_agent(
        self,
        agent: Agent,
        tool_defs: list[dict[str, Any]],
        cache_key: Optional[str] = None,
    ) -> Agent:
        agent.bind_factory(self)
        if self._llm_provider:
            agent.llm.set_provider(self._llm_provider)

        self._register_tools(agent, tool_defs)
        agent.tools.scrub_env = self._build_security_config().scrub_subprocess_env

        if cache_key:
            self._agents[cache_key] = agent
        return agent

    def _build_llm_config(self, llm_data: dict[str, Any]) -> LLMConfig:
        """Build LLM config from merged YAML data."""
        from ..llm.model_profile import get_default_model_name
        return LLMConfig(
            model=llm_data.get("model", get_default_model_name()),
            temperature=llm_data.get("temperature", 0.7),
            max_tokens=llm_data.get("max_tokens", 4096),
            top_p=llm_data.get("top_p", 1.0),
            stream=llm_data.get("stream", True),
            timeout=llm_data.get("timeout", 60.0),
        )

    def _build_memory_config(self) -> MemoryConfig:
        """Build memory config from global settings."""
        settings = self._get_settings()
        memory_settings = settings.memory
        return MemoryConfig(
            max_working_entries=memory_settings.get("max_working_entries", 10),
            enable_persistence=memory_settings.get("enable_persistence", True),
            enable_session_save=memory_settings.get("enable_session_save", True),
            enable_daily_log=memory_settings.get("enable_daily_log", True),
            enable_working_memory=memory_settings.get("enable_working_memory", True),
            heartbeat_interval_hours=memory_settings.get("heartbeat_interval_hours", 24),
        )

    def _build_tool_config(self) -> ToolConfig:
        """Build tool config from global settings."""
        settings = self._get_settings()
        tool_settings = settings.tools
        return ToolConfig(
            max_concurrent_calls=tool_settings.get("max_concurrent_calls", 5),
            default_timeout=tool_settings.get("default_timeout", 30.0),
            enable_approval=tool_settings.get("enable_approval", False),
        )

    def _build_plan_config(self) -> PlanConfig:
        """Build plan config from global settings."""
        settings = self._get_settings()
        planning_settings = settings.planning
        return PlanConfig(
            max_depth=planning_settings.get("max_depth", 5),
            max_subtasks=planning_settings.get("max_subtasks", 10),
            enable_parallel=planning_settings.get("enable_parallel", True),
            max_parallel_subtasks=planning_settings.get("max_parallel_subtasks", 3),
            max_total_delegations=planning_settings.get("max_total_delegations", 20),
            max_branch_delegations=planning_settings.get("max_branch_delegations", 6),
            fail_fast_on_parallel_error=planning_settings.get("fail_fast_on_parallel_error", False),
        )

    def _build_governance_config(self) -> GovernanceConfig:
        """Build the governance config (audit/enforce) from global settings."""
        return GovernanceConfig.from_dict(self._get_settings().governance)

    def _build_security_config(self) -> SecurityConfig:
        """Build the security config from global settings."""
        return SecurityConfig.from_dict(self._get_settings().security)

    def _build_harness_config(self) -> HarnessConfig:
        """Build the harness config (execution path switch) from global settings."""
        return HarnessConfig.from_dict(self._get_settings().harness)

    def _register_tools(
        self,
        agent: Agent,
        tool_defs: list[dict[str, Any]],
    ) -> None:
        if tool_defs is not None:
            declared_tools = tool_defs
        else:
            declared_tools = self._default_tool_defs_for_profile(agent.config.get_profile())
        for tool_def in declared_tools:
            self._attach_tool_definition(agent, tool_def)

    def _default_tool_defs_for_profile(self, profile: AgentProfile) -> list[dict[str, Any]]:
        return [{"name": tool_name} for tool_name in profile.tools]

    def _attach_tool_definition(
        self,
        agent: Agent,
        tool_def: dict[str, Any],
    ) -> None:
        requested_name = tool_def.get("name")
        if not requested_name:
            return
        if agent.tools.get_tool(requested_name) is not None:
            return

        builtin_tool = self._make_builtin_tool(requested_name, tool_def.get("description"))
        if builtin_tool is not None:
            agent.register_tool_instance(builtin_tool)
            return

        handler = self._get_tool_handler(requested_name)
        if handler is None:
            emit_fallback(
                FALLBACK_UNKNOWN_TOOL_SKIPPED,
                "配置中的工具名不是内置工具，也没有登记处理函数，已跳过",
                agent=agent,
                tool=requested_name,
            )
            return
        agent.register_tool(
            name=requested_name,
            description=tool_def.get("description", f"Tool: {requested_name}"),
            parameters=tool_def.get("parameters", {}),
            handler=handler,
            required=tool_def.get("parameters", {}).get("required", []),
        )

    def _make_builtin_tool(
        self,
        requested_name: str,
        description: Optional[str] = None,
    ) -> Optional[BaseTool]:
        canonical_name = self.BUILTIN_TOOL_ALIASES.get(requested_name, requested_name)
        tavily_api_key = os.getenv("TAVILY_API_KEY")
        builtin_map = {
            tool.name: tool
            for tool in get_builtin_tools(
                llm_provider=self._llm_provider,
                tavily_api_key=tavily_api_key,
            )
        }
        tool = builtin_map.get(canonical_name)
        if tool is None:
            return None
        if requested_name == canonical_name and not description:
            return tool
        return self._alias_tool(tool, requested_name, description)

    def _alias_tool(
        self,
        tool: BaseTool,
        alias_name: str,
        description: Optional[str] = None,
    ) -> BaseTool:
        alias_description = description or tool.description
        base_tool = tool

        class AliasedTool(BaseTool):
            name = alias_name
            description = alias_description
            parameters_model = base_tool.parameters_model
            category = base_tool.category
            tags = base_tool.tags
            version = base_tool.version

            async def execute(self, params, ctx):
                return await base_tool.execute(params, ctx)

        return AliasedTool()

    def _get_tool_handler(self, name: str) -> Optional[Callable]:
        if name in self._tool_handlers:
            return self._tool_handlers[name]
        return None

    def list_available(self) -> list[str]:
        """List available persisted agent ids."""
        return self.loader.list_agents()

    def get_settings(self) -> GlobalSettings:
        """Get global settings."""
        return self._get_settings()

    def get_agent(self, agent_id: str) -> Optional[Agent]:
        """Get a previously created agent."""
        return self._agents.get(agent_id)

    def clear_agents(self) -> None:
        """Clear cached agents."""
        self._agents.clear()

    def reload(self, agent_id: str) -> Agent:
        """Reload a static agent config and rebuild the agent."""
        if agent_id in self._agents:
            del self._agents[agent_id]
        self.loader.reload(agent_id)
        return self.create(agent_id)

    def create_from_dict(
        self,
        config_dict: dict[str, Any],
        cache_key: Optional[str] = None,
    ) -> Agent:
        """Create an agent from a raw config dict."""
        workflow_data = config_dict.get("workflow")
        workflow = WorkflowConfig.from_dict(workflow_data) if workflow_data else None

        config_data = AgentConfigData(
            name=config_dict.get("name", "Agent"),
            description=config_dict.get("description", ""),
            role=config_dict.get("role", "worker"),
            llm=config_dict.get("llm", {}),
            behavior=config_dict.get("behavior", {}),
            system_prompt=config_dict.get("system_prompt", ""),
            tools=config_dict.get("tools", []),
            parent=config_dict.get("parent", ""),
            children=config_dict.get("children", []),
            workflow=workflow,
        )

        config_data = self.loader.merge_global_settings(config_data)
        return self._build_agent(config_data, cache_key=cache_key)

    async def create_runtime_child(
        self,
        parent_agent: Agent,
        requirement: SubAgentRequirement,
        depth: int,
    ) -> RuntimeChildArtifacts:
        """Create a runtime child agent and persist its generated config."""
        if self._workspace_manager is None:
            raise RuntimeError("Workspace manager is required for runtime child agents")
        if parent_agent.workspace_path is None:
            raise RuntimeError("Parent agent must be bound to a workspace before delegating")

        staging_config = self._build_staging_config()
        if staging_config.enabled and not requirement.stored_agent:
            reusable = self._match_reusable(requirement)
            if reusable is not None:
                requirement = replace(requirement, stored_agent=reusable)
        stored: Optional[dict[str, Any]] = None
        source = SOURCE_GENERATED
        type_hash_value = ""
        staged_id: Optional[str] = None
        if requirement.stored_agent:
            stored, source, type_hash_value, staged_id = self._load_stored_agent(
                requirement.stored_agent
            )
            requirement = self._requirement_from_stored(requirement, stored)
        config_dict, selection = self._build_runtime_child_config(parent_agent, requirement, depth)
        if stored is not None:
            config_dict["system_prompt"] = stored.get("system_prompt", config_dict["system_prompt"])
            config_dict["tools"] = [{"name": name} for name in requirement.required_tools]
        elif staging_config.enabled:
            from fractalclaw.orchestration.catalog import builtin_tool_names

            check_builtin_tools(
                [item["name"] for item in config_dict["tools"]],
                builtin_tool_names(),
            )
        child = self.create_from_dict(config_dict)
        child_workspace = await self._workspace_manager.create_agent_workspace(
            child,
            parent_workspace=parent_agent.workspace_path,
        )
        child.set_workspace(child_workspace, self._workspace_manager)

        config_path = child_workspace / "runtime_agent.yaml"
        with open(config_path, "w", encoding="utf-8") as f:
            yaml.dump(config_dict, f, allow_unicode=True, default_flow_style=False, sort_keys=False)

        if stored is None and staging_config.enabled:
            entry = stage_generated(
                self._staging_store(),
                config_dict,
                one_line(requirement.task_description),
                datetime.now(),
            )
            staged_id = entry.id
            source = "staged"
            type_hash_value = type_hash(entry)
        if stored is not None and source == "staged" and staged_id is not None:
            self._staging_store().record_call(staged_id, datetime.now())

        if source != SOURCE_GENERATED:
            # 暂存、builtin、promoted 的子节点都走受限命令执行；generated 保持原行为
            self._authorize_stored_child(child, stored or {})

        self._agents[child.id] = child
        return RuntimeChildArtifacts(
            agent=child,
            config=config_dict,
            config_path=config_path,
            model_selection=selection,
            source=source,
            type_hash=type_hash_value,
            staged_id=staged_id,
        )

    def _staging_store(self) -> StagingStore:
        return StagingStore(self.loader.config_dir / "staged_agents")

    def _build_staging_config(self) -> StagingConfig:
        return StagingConfig.from_dict(self._get_settings().staging)

    def _authorize_stored_child(self, child: Agent, stored: dict[str, Any]) -> None:
        """暂存与已转正类型的子节点：受限命令执行，按类型或默认级别；强制执行（与 v2 执行者一致）。

        暂存项没有审核级别，取默认的 restricted 与 python。
        """
        from fractalclaw.common.governance import Authorization

        if child.workspace_path is None:
            return
        resolved = str(Path(child.workspace_path).resolve())
        child.tools.set_authorization(
            Authorization(
                mode="enforce",
                readable=(resolved,),
                writable=(resolved,),
                command_level=str(stored.get("command_level", DEFAULT_STAGED_COMMAND_LEVEL)),
                command_allowlist=tuple(stored.get("command_allowlist", DEFAULT_STAGED_ALLOWLIST)),
            )
        )

    def _match_reusable(self, requirement: SubAgentRequirement) -> Optional[str]:
        """生成之前先找描述相似的暂存或已转正 agent；找到则复用，不再生成。"""
        from fractalclaw.staging.match import best_match

        index = build_index(self.loader.config_dir, self._staging_store())
        candidates = [(item.id, item.description) for item in index]
        return best_match(one_line(requirement.task_description), candidates)

    def staging_index(self) -> Optional[list[IndexItem]]:
        """开关开启时返回规划者可见的索引，关闭时返回 None。"""
        if not self._build_staging_config().enabled:
            return None
        return build_index(self.loader.config_dir, self._staging_store())

    def _load_stored_agent(
        self,
        name: str,
    ) -> tuple[dict[str, Any], str, str, Optional[str]]:
        """按名称取暂存或类型目录中的 agent：返回 (载荷, 来源, 类型哈希, 暂存标识)。"""
        from fractalclaw.orchestration.catalog import CatalogError, load_catalog
        from fractalclaw.staging.store import STATUS_CLEARED

        store = self._staging_store()
        try:
            entry = store.get(name)
        except KeyError:
            entry = None
        if entry is not None:
            if entry.status == STATUS_CLEARED:
                raise StagingError(f"{name} 的配置已被清理，不能选用；同样需求会重新生成")
            try:
                return store.read_config(name), "staged", type_hash(entry), name
            except FileNotFoundError as exc:
                raise StagingError(f"{name} 的配置文件缺失：{exc}") from exc
        types_dir = self.loader.config_dir / "agent_types"
        try:
            catalog = load_catalog(types_dir) if any(types_dir.glob("*.yaml")) else None
        except CatalogError as exc:
            raise StagingError(f"类型目录无法加载：{exc}") from exc
        if catalog is not None and name in catalog.types:
            agent_type = catalog.types[name]
            source = "builtin" if name in BUILTIN_TYPE_IDS else "promoted"
            digest = hashlib.sha256((types_dir / f"{name}.yaml").read_bytes()).hexdigest()[:12]
            payload = {
                "system_prompt": agent_type.prompt_template,
                "tools": agent_type.tools,
                "command_level": agent_type.command_level,
                "command_allowlist": list(agent_type.command_allowlist),
            }
            return payload, source, digest, None
        raise StagingError(f"索引中没有名称为 {name!r} 的 agent")

    @staticmethod
    def _requirement_from_stored(
        requirement: SubAgentRequirement,
        stored: dict[str, Any],
    ) -> SubAgentRequirement:
        tools = stored.get("tools") or []
        names = [item["name"] if isinstance(item, dict) else str(item) for item in tools]
        return replace(requirement, required_tools=names)

    def _build_runtime_child_config(
        self,
        parent_agent: Agent,
        requirement: SubAgentRequirement,
        depth: int,
    ) -> tuple[dict[str, Any], Optional[SelectionResult]]:
        profile = self._infer_profile(requirement.agent_type)
        tool_names = self._resolve_runtime_tools(requirement, profile)
        task_profile = self._build_task_profile(requirement, profile, depth)
        llm_data, selection = self._select_llm_for_runtime_child(parent_agent, profile, task_profile, depth)
        behavior = self._build_runtime_behavior(profile, task_profile, depth)
        lineage = requirement.parameters.get("lineage", {})

        config = {
            "name": requirement.agent_name,
            "description": requirement.task_description,
            "role": self._profile_to_role(profile).value,
            "llm": llm_data,
            "behavior": behavior,
            "system_prompt": self._build_runtime_system_prompt(requirement, profile),
            "tools": [{"name": tool_name} for tool_name in tool_names],
            "metadata": {
                "runtime_generated": True,
                "agent_type": requirement.agent_type,
                "expected_output": requirement.expected_output,
                "parameters": requirement.parameters,
                "parent_agent": parent_agent.name,
                "lineage": {
                    "parent_agent_id": lineage.get("parent_agent_id", parent_agent.id),
                    "branch_path": lineage.get("branch_path", "root"),
                    "wave_id": lineage.get("wave_id"),
                    "task_id": lineage.get("task_id"),
                },
                "model_selection": {
                    "model": llm_data.get("model"),
                    "reason": (
                        selection.reason
                        if selection
                        else llm_data.get("selection_reason", "inherited_parent_model")
                    ),
                },
            },
        }
        return config, selection

    def _infer_profile(self, agent_type: str) -> AgentProfile:
        agent_type_lower = agent_type.lower()
        if "coord" in agent_type_lower:
            return AgentProfile.coordinator()
        if any(token in agent_type_lower for token in ["code", "coder", "research", "analyst", "special"]):
            return AgentProfile.specialist()
        return AgentProfile.worker()

    def _profile_to_role(self, profile: AgentProfile) -> AgentRole:
        name_to_role = {
            "root": AgentRole.ROOT,
            "coordinator": AgentRole.COORDINATOR,
            "worker": AgentRole.WORKER,
            "specialist": AgentRole.SPECIALIST,
        }
        return name_to_role.get(profile.name, AgentRole.WORKER)

    def _resolve_runtime_tools(
        self,
        requirement: SubAgentRequirement,
        profile: AgentProfile,
    ) -> list[str]:
        requested = [
            self.BUILTIN_TOOL_ALIASES.get(tool_name, tool_name)
            for tool_name in requirement.required_tools
        ]
        if requested:
            return list(dict.fromkeys(requested))

        agent_type_lower = requirement.agent_type.lower()
        for key, tools in self.RUNTIME_TYPE_TOOLS.items():
            if key in agent_type_lower:
                return tools.copy()
        return profile.tools.copy()

    def _build_task_profile(
        self,
        requirement: SubAgentRequirement,
        profile: AgentProfile,
        depth: int,
    ) -> TaskProfile:
        from fractalclaw.llm.task_classifier import classify_by_keywords, classification_to_analysis_dict

        text = " ".join(
            [
                requirement.agent_type,
                requirement.task_description,
                requirement.expected_output,
                " ".join(requirement.required_tools),
            ]
        ).lower()

        is_coordinator = profile.name == "coordinator"
        result = classify_by_keywords(text, is_coordinator=is_coordinator)

        analysis = classification_to_analysis_dict(result)
        analysis["budget_sensitive"] = True
        analysis["estimated_tokens"] = 1200
        analysis["depth"] = depth
        analysis["max_depth"] = self._build_plan_config().max_depth

        if result.task_type in {"research", "reasoning"}:
            if result.complexity == "simple":
                analysis["complexity"] = "medium"
            analysis["budget_sensitive"] = False

        if requirement.expected_output:
            analysis["importance"] = "high"

        return TaskProfile.from_analysis(analysis)

    def _select_llm_for_runtime_child(
        self,
        parent_agent: Agent,
        profile: AgentProfile,
        task_profile: TaskProfile,
        depth: int,
    ) -> tuple[dict[str, Any], Optional[SelectionResult]]:
        parent_llm = parent_agent.config.llm_config or self._build_llm_config({})
        selection: Optional[SelectionResult] = None
        chosen_model = parent_llm.model
        chosen_provider = None
        selection_reason = "inherited_parent_model"

        task_type = task_profile.task_type.value if hasattr(task_profile.task_type, 'value') else "general"

        if self._model_router:
            routed = self._model_router.route(task_type)
            if routed:
                chosen_model = routed.model
                chosen_provider = routed.provider
                selection_reason = f"任务类型 {task_type} 路由到 {routed.provider}/{routed.model} (来源: {routed.source})"

        if not chosen_provider:
            try:
                selection = self._smart_model_selector.select(task_profile)
                if selection:
                    chosen_model = selection.model.name
                    selection_reason = selection.reason
            except Exception:
                selection = None

        if profile.model_preference == "strong":
            chosen_model = parent_llm.model
            chosen_provider = None
            selection_reason = "profile_requires_strong_model"

        max_depth = self._build_plan_config().max_depth
        decay_rate = 0.3
        depth_factor = 1.0 - (depth / max(max_depth, 1)) * decay_rate
        if depth_factor < 0.4 and profile.model_preference != "strong":
            from fractalclaw.llm.model_profile import get_fast_model_name
            fast_model = get_fast_model_name()
            if fast_model:
                chosen_model = fast_model
                selection_reason = f"depth_decay(depth={depth}, factor={depth_factor:.2f})"

        temperature = 0.2 if task_profile.requires_code else 0.4 if task_profile.requires_reasoning else 0.6
        llm_data = {
            "model": chosen_model,
            "temperature": temperature,
            "max_tokens": min(parent_llm.max_tokens, 4096),
            "stream": False,
            "selection_reason": selection_reason,
        }
        if chosen_provider:
            llm_data["provider"] = chosen_provider

        return llm_data, selection

    def _build_runtime_behavior(
        self,
        profile: AgentProfile,
        task_profile: TaskProfile,
        depth: int,
    ) -> dict[str, Any]:
        max_depth = self._build_plan_config().max_depth
        planning_enabled = depth < max_depth and profile.enable_planning

        return {
            "max_iterations": profile.max_iterations,
            "enable_planning": planning_enabled,
            "enable_reflection": profile.enable_reflection,
            "max_replan_attempts": 2,
        }

    def _build_runtime_system_prompt(
        self,
        requirement: SubAgentRequirement,
        profile: AgentProfile,
    ) -> str:
        expected_output = requirement.expected_output or "Provide a concrete execution result."
        return "\n".join(
            [
                f"You are {requirement.agent_name}, a {profile.name} agent in FractalClaw's recursive execution tree.",
                "You must execute work with tools when tools are available.",
                "If the task is still too complex and planning is enabled, decompose it into smaller delegated tasks.",
                f"Primary task: {requirement.task_description}",
                f"Expected output: {expected_output}",
            ]
        )
