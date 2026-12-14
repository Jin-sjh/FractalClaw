# artifact-aggregation Specification

## Purpose

`v2` 路径下按波次把子任务的结果合并进根工作区：只合并通过验收、事先声明过的产物，有依赖的子任务按依赖顺序覆盖，下游从根工作区取得上游的产物。

## Requirements

### Requirement: 只合并通过验收的声明产物
每个波次全部结束后，系统 SHALL 把该波次中最终通过验收的子任务所声明的产物，从通过的那次尝试的工作区复制到根工作区。未声明的文件和未通过验收的子任务的任何文件 SHALL NOT 进入根工作区。

#### Scenario: 未声明的文件不合并
- **GIVEN** 子任务声明产物 `deps.py`，执行者还写了 `scratch.txt`，验收通过
- **WHEN** 波次结束
- **THEN** 根工作区中有 `deps.py`，没有 `scratch.txt`

#### Scenario: 未通过的子任务不合并
- **GIVEN** 子任务经全部修复仍未通过，最后一次尝试写出了 `deps.py`
- **WHEN** 波次结束
- **THEN** 根工作区中没有该尝试的 `deps.py`

#### Scenario: 取通过的那次尝试
- **GIVEN** 小模型的尝试写出了错误的 `deps.py`，升级后的尝试通过
- **WHEN** 波次结束
- **THEN** 根工作区中的 `deps.py` 是升级后那次尝试的版本

### Requirement: 按依赖顺序覆盖
有依赖关系的子任务声明相同产物路径时，下游的版本 SHALL 覆盖上游的版本。同一波次内出现两个子任务写同一路径时，系统 SHALL 发出违规事件，保留先完成的版本。

#### Scenario: 下游覆盖上游
- **GIVEN** 子任务 b 依赖 a，两者都声明 `src/app.py` 并都通过
- **WHEN** 两个波次结束
- **THEN** 根工作区中的 `src/app.py` 是 b 的版本

### Requirement: v2 路径的运行结果
`v2` 路径下所有子任务通过时运行结果 SHALL 为成功；否则为失败，错误中列出失败和被跳过的子任务。`v2` 路径 SHALL NOT 执行现有路径的聚合逻辑和配置文件片段合并。

#### Scenario: 全部通过
- **GIVEN** 计划中的子任务全部通过
- **WHEN** 运行结束
- **THEN** 运行结果为成功，根工作区包含全部声明产物

#### Scenario: 有子任务失败
- **GIVEN** 一个子任务最终失败
- **WHEN** 运行结束
- **THEN** 运行结果为失败，错误中指出该子任务
