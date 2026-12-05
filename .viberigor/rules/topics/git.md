# Git 工作流（项目约定）

通用做法见 `vr-git-workflow-and-versioning`。本文只写这个项目的约定和与 Skill 不同的地方。

## 项目约定

- 提交信息使用 Conventional Commits 前缀：`feat`、`fix`、`docs`、`refactor`、`chore`，可带 scope（如 `feat(agent): …`）。冒号后中英文均可，现有历史中两者都有。依据：`git log`。
- 修改已有 Skill 或工程体系文件的提交用 `chore:`。
- 任务在当前分支上进行，不使用 worktree（见 `.viberigor/workflow/engineering.md` 的提交约定）。
- 推送、开 PR、合并、发布每一步都要发起人当次明确同意。

## 与 Skill 的差异

- `vr-git-workflow-and-versioning` 中涉及 worktree 的做法，本项目改为在当前工作区执行。
