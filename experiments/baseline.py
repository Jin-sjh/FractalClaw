"""在同一任务集上依次跑对照组（默认 A、B、L），输出指标表，结果写入文件。

用法：
    python -m experiments.baseline --tasks experiments/tasks/baseline.yaml [--groups A,B,L]
        [--split dev|holdout|all] [--groups-file experiments/groups.yaml]
        [--output-dir experiments/results] [--work-dir <各次运行的工作区根>]

真实运行需要在 experiments/groups.yaml 填好 strong、small 模型，并在 .env 中配置对应提供方的凭据。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from experiments.harness.gates import evaluate_present, format_gates
from experiments.harness.groups import GroupConfig, apply_group, load_groups
from experiments.harness.metrics import format_table, summarize_groups
from experiments.harness.runner import AgentBuilder, ExperimentRunner
from experiments.harness.taskset import ExperimentTask, TaskSetError, load_taskset
from fractalclaw.agent.base import Agent, AgentConfig
from fractalclaw.memory import MemoryConfig

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GROUPS_FILE = REPO_ROOT / "experiments" / "groups.yaml"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "experiments" / "results"


def _make_provider(group: GroupConfig) -> Any:
    """按对照组创建模型提供方，凭据取自 .env。"""
    from dotenv import load_dotenv

    from fractalclaw.llm import ProviderPool

    load_dotenv(REPO_ROOT / ".env")
    provider_name = group.provider or os.getenv("DEFAULT_PROVIDER", "openai")
    provider = ProviderPool().get_provider(provider_name)
    if provider is None:
        raise ValueError(f"无法创建提供方 {provider_name}，请检查 .env 中的凭据")
    return provider


def _make_v2_provider(group: GroupConfig) -> Any:
    """v2 组的根节点提供方：按模型登记表中该模型的提供方确定，不读 DEFAULT_PROVIDER。"""
    from dotenv import load_dotenv

    from fractalclaw.orchestration.providers import ProviderResolver

    load_dotenv(REPO_ROOT / ".env")
    resolver = ProviderResolver.from_models_file(REPO_ROOT / "configs" / "models.yaml")
    return resolver.resolve(group.model or "").provider


def isolated_memory_config(global_memory_path: str) -> MemoryConfig:
    """实验用的记忆配置：只保留本次运行内的记忆，不读写项目记忆、会话、日志和共享的全局记忆。

    设计子系统 12 要求实验中关闭项目记忆和长期记忆，否则前面任务留下的记忆会带进后面的任务。
    """
    return MemoryConfig(
        enable_persistence=False,
        enable_session_save=False,
        enable_daily_log=False,
        enable_working_memory=False,
        heartbeat_interval_hours=0,
        global_memory_path=global_memory_path,
    )


def build_real_agent(group: GroupConfig, task: ExperimentTask, config: AgentConfig) -> Agent:
    """用真实模型构造根节点：提供方取自 .env，配置默认值取自 configs/settings.yaml。

    根节点和它运行中派生的子节点都用 isolated_memory_config，全局记忆放在本次运行独有的临时目录。
    """
    if not group.model:
        raise ValueError(
            f"对照组 {group.name} 没有配置模型：在 experiments/groups.yaml 的 models 中填写 "
            f"{group.model_role or 'model'} 对应的模型标识"
        )
    from fractalclaw.agent.factory import AgentFactory

    memory_dir = tempfile.mkdtemp(prefix=f"fractalclaw-exp-{group.name}-{task.id}-")

    class _ExperimentFactory(AgentFactory):
        def _build_memory_config(self) -> MemoryConfig:
            return isolated_memory_config(memory_dir)

    provider = _make_v2_provider(group) if group.protocol == "v2" else _make_provider(group)
    factory = _ExperimentFactory(config_dir=REPO_ROOT / "configs", llm_provider=provider)
    config.memory_config = isolated_memory_config(memory_dir)
    if config.plan_config is None:
        config.plan_config = factory._build_plan_config()
    if config.llm_config is None:
        config.llm_config = factory._build_llm_config({})
    return factory.create_from_config(apply_group(config, group))


def _parse_args(argv: Optional[list[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m experiments.baseline")
    parser.add_argument("--tasks", required=True, help="任务集 YAML 文件")
    parser.add_argument("--groups", default="A,B,L", help="逗号分隔的对照组，默认 A,B,L")
    parser.add_argument("--groups-file", default=str(DEFAULT_GROUPS_FILE))
    parser.add_argument(
        "--split", default="dev", choices=["dev", "holdout", "all"], help="默认只跑开发集"
    )
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument(
        "--work-dir", default=None, help="各次运行的工作区根，默认为结果目录下的 runs/<时间戳>"
    )
    return parser.parse_args(argv)


async def run_baseline(
    argv: Optional[list[str]] = None, agent_builder: Optional[AgentBuilder] = None
) -> int:
    args = _parse_args(argv)
    group_names = [g.strip() for g in args.groups.split(",") if g.strip()]
    # 配置问题在运行任何任务之前报出：否则每个任务都记为失败，结果文件看起来像一次真实的 0% 基线
    try:
        taskset = load_taskset(args.tasks)
        groups = load_groups(args.groups_file)
        selected = groups.select(group_names)
    except (OSError, TaskSetError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    if agent_builder is None:
        unconfigured = [g for g in selected if not g.model]
        if unconfigured:
            names = "、".join(f"{g.name}（{g.model_role or 'model'}）" for g in unconfigured)
            print(
                f"错误：对照组 {names} 没有配置模型，请在 {args.groups_file} 的 models 中填写",
                file=sys.stderr,
            )
            return 2
    tasks = taskset.select(None if args.split == "all" else args.split)
    if not tasks:
        print(f"任务集 {taskset.name} 中没有 split={args.split} 的任务", file=sys.stderr)
        return 1

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    output_dir = Path(args.output_dir)
    work_dir = Path(args.work_dir) if args.work_dir else output_dir / "runs" / stamp
    runner = ExperimentRunner(groups, agent_builder or build_real_agent, work_dir)
    results = await runner.run(tasks, group_names)
    metrics = summarize_groups(results)
    gates = evaluate_present(metrics)

    output_dir.mkdir(parents=True, exist_ok=True)
    result_file = output_dir / f"{stamp}.json"
    result_file.write_text(
        json.dumps(
            {
                "created_at": datetime.now().isoformat(),
                "taskset": {"name": taskset.name, "source": taskset.source, "split": args.split},
                "groups": {name: groups.groups[name].to_dict() for name in group_names},
                "metrics": metrics,
                "gates": [
                    {"name": g.name, "verdict": g.verdict, "detail": g.detail} for g in gates
                ],
                "results": [r.to_dict() for r in results],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(format_table(metrics))
    print(format_gates(gates))
    print(f"\n结果文件：{result_file}")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    return asyncio.run(run_baseline(argv))


if __name__ == "__main__":
    sys.exit(main())
