# Tools 目录规则（src/fractalclaw/tools）

适用于 `src/fractalclaw/tools/` 下的全部文件。通用做法见 Skill，本文只写这里特有的约定。

## 约定

- 文件类工具的路径判定必须作用于工具实际打开的那个路径：先按工作区解析，再判定，再打开同一个路径。遍历目录的工具（`search`、`find_files`）对根目录判定之外，还要对遍历到的每个目录和文件判定（`ToolContext.path_allowed`），跳过解析后在授权目录之外的条目（符号链接、连接点）。来源：`m4-secure-defaults` 的 `knowledge.md`。
- 新增带文件路径的工具必须经 `ToolContext.check_path`；`tests/test_enforce_paths.py::test_every_type_tool_checks_paths` 会检查 `v2` 类型工具集里的工具。`bash` 不靠路径判定，靠受限命令执行（不经 shell、白名单、固定工作目录、忽略 `cwd` 和 `env` 参数）；这不是沙箱。来源：同上。
- 工具上下文可能由调用方自带：凡是依赖上下文里的授权、工作区的逻辑，都要在 `ToolManager.execute` 里保证外部传入的上下文也带着管理器的授权和工作区。来源：同上。

## 验证

- 改工具或授权：`pytest tests/test_enforce_paths.py tests/test_bash_restricted.py tests/test_bash_scrub.py tests/test_authorization.py tests/test_access_audit.py -q`
- 以上命令通过不代表全量通过，完成前仍要跑 `pytest tests/ -q`。符号链接相关用例在没有创建符号链接权限的 Windows 环境会被跳过，要在有权限的环境补跑。
