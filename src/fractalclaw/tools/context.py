"""Tool execution context for FractalClaw tools system."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Optional

if TYPE_CHECKING:
    from fractalclaw.common.governance import Authorization
    from fractalclaw.tools.permission import PermissionManager, PermissionRequest, PermissionResult


@dataclass
class ToolContext:
    """Tool execution context providing session info and permission access.

    This context is passed to tool execute methods and provides:
    - Session and message identification
    - Permission checking and requesting
    - Metadata recording
    - Abort signal handling
    - Workspace path for file operations

    Example:
        async def execute(self, params: ReadParameters, ctx: ToolContext) -> ToolResult:
            # Request permission
            await ctx.ask_permission(PermissionRequest(
                permission="read",
                patterns=[params.file_path],
                always=["*"]
            ))

            # Record metadata
            ctx.metadata("Reading file", {"path": params.file_path})

            # Execute tool logic
            content = await self._read_file(params.file_path)
            return ToolResult(title="file.txt", output=content)
    """

    session_id: str
    message_id: str
    agent_name: str
    call_id: Optional[str] = None
    depth: int = 0
    parent_call_id: Optional[str] = None
    workspace_path: Optional[str] = None

    _permission_manager: Optional["PermissionManager"] = field(default=None, repr=False)
    _metadata_entries: list[dict[str, Any]] = field(default_factory=list, repr=False)
    _on_abort: Optional[Callable[[], bool]] = field(default=None, repr=False)
    _permission_callback: Optional[
        Callable[["PermissionRequest"], "PermissionResult"]
    ] = field(default=None, repr=False)
    _audit_callback: Optional[Callable[[dict[str, Any]], None]] = field(default=None, repr=False)
    # v2 执行者的授权；没有授权的节点（legacy、根规划者）只审计
    authorization: Optional["Authorization"] = field(default=None, repr=False)
    # 启动子进程前清除继承环境中的密钥（security.scrub_subprocess_env）
    scrub_env: bool = False

    def set_audit_callback(self, callback: Optional[Callable[[dict[str, Any]], None]]) -> None:
        """设置审计回调。越界访问等审计信息经它上报，不影响操作本身。"""
        self._audit_callback = callback

    def audit(self, info: dict[str, Any]) -> None:
        """上报一条审计信息；没有设置回调时忽略。"""
        if self._audit_callback is not None:
            self._audit_callback(info)

    def check_path(
        self,
        path: str,
        access: str,
        tool: str,
        original: Optional[str] = None,
    ) -> None:
        """判定工具实际访问的路径是否在工作区之内；越界时上报审计信息，不拦截。

        没有工作区或没有审计回调时不做判定。带授权且模式为 enforce 时越界会被拒绝：
        先上报决定为 denied 的审计信息，再抛出 PermissionDeniedError。强制分支不依赖审计回调，
        没有回调也照样拒绝（失败时关闭）。
        """
        from fractalclaw.common.paths import judge_path

        auth = self.authorization
        if auth is not None and auth.enforcing:
            if not os.path.isabs(path) and auth.workspace:
                # 判定的路径必须就是工具实际打开的路径：相对路径以授权的工作区为基准
                path = os.path.join(auth.workspace, path)
            roots = auth.writable if access == "write" else auth.readable
            try:
                judgements = [judge_path(path, root) for root in roots]
            except (OSError, ValueError):
                # 路径无法解析（例如含 NUL 字节）：按越界处理，拒绝并审计
                judgements = []
            if judgements and any(j.inside for j in judgements):
                return
            resolved = judgements[0].resolved if judgements else path
            self.audit(
                {
                    "kind": "path_outside_workspace",
                    "tool": tool,
                    "access": access,
                    "path": original if original is not None else path,
                    "resolved": str(resolved),
                    "workspace": str(roots[0]) if roots else "",
                    "decision": "denied",
                    "mode": "enforce",
                }
            )
            from fractalclaw.tools.permission import PermissionDeniedError

            raise PermissionDeniedError(
                access,
                [original if original is not None else path],
                f"路径在工作区之外，已拒绝：{original if original is not None else path}",
            )

        if not self.workspace_path or self._audit_callback is None:
            return
        judgement = judge_path(path, self.workspace_path)
        if judgement.inside:
            return
        self.audit(
            {
                "kind": "path_outside_workspace",
                "tool": tool,
                "access": access,
                "path": original if original is not None else path,
                "resolved": str(judgement.resolved),
                "workspace": str(judgement.workspace),
                "decision": "allowed",
                "mode": "audit",
            }
        )

    def path_allowed(self, path: str, access: str = "read") -> bool:
        """带授权且 enforce 时，路径（解析符号链接和连接点之后）是否在授权目录内；
        其余情况恒为 True。

        遍历目录的工具用它逐个条目判定，跳过指向工作区之外的符号链接和连接点。
        """
        auth = self.authorization
        if auth is None or not auth.enforcing:
            return True
        from fractalclaw.common.paths import judge_path

        roots = auth.writable if access == "write" else auth.readable
        try:
            return any(judge_path(path, root).inside for root in roots)
        except (OSError, ValueError):
            return False

    def set_permission_manager(self, manager: "PermissionManager") -> None:
        """Set the permission manager for this context."""
        self._permission_manager = manager

    def set_permission_callback(
        self, callback: Callable[["PermissionRequest"], "PermissionResult"]
    ) -> None:
        """Set a callback for permission requests.

        This allows custom permission handling, e.g., prompting the user.
        """
        self._permission_callback = callback

    def set_abort_handler(self, handler: Callable[[], bool]) -> None:
        """Set an abort handler that returns True if execution should stop."""
        self._on_abort = handler

    async def ask_permission(self, request: "PermissionRequest") -> bool:
        """Request permission for an action.

        Args:
            request: The permission request describing the action

        Returns:
            True if permission is granted, False otherwise

        Raises:
            PermissionDeniedError: If permission is denied and strict mode is enabled
        """
        from fractalclaw.tools.permission import PermissionDeniedError

        if self._permission_callback is not None:
            result = self._permission_callback(request)
            if result.granted:
                return True
            raise PermissionDeniedError(
                request.permission, request.patterns, result.reason or "Permission denied"
            )

        if self._permission_manager is not None:
            result = await self._permission_manager.check(request)
            if result.granted:
                return True
            raise PermissionDeniedError(
                request.permission, request.patterns, result.reason or "Permission denied"
            )

        return True

    def metadata(self, title: str, data: Optional[dict[str, Any]] = None) -> None:
        """Record metadata about the tool execution.

        Args:
            title: A short title for this metadata entry
            data: Optional additional data
        """
        entry: dict[str, Any] = {"title": title}
        if data:
            entry["data"] = data
        self._metadata_entries.append(entry)

    def get_metadata(self) -> list[dict[str, Any]]:
        """Get all recorded metadata entries."""
        return self._metadata_entries.copy()

    def is_aborted(self) -> bool:
        """Check if execution should be aborted."""
        if self._on_abort is None:
            return False
        return self._on_abort()

    def create_child_context(self, call_id: str) -> "ToolContext":
        """Create a child context for nested tool calls."""
        return ToolContext(
            session_id=self.session_id,
            message_id=self.message_id,
            agent_name=self.agent_name,
            call_id=call_id,
            depth=self.depth + 1,
            parent_call_id=self.call_id,
            workspace_path=self.workspace_path,
            _permission_manager=self._permission_manager,
            _on_abort=self._on_abort,
            _permission_callback=self._permission_callback,
            _audit_callback=self._audit_callback,
            authorization=self.authorization,
            scrub_env=self.scrub_env,
        )

    def resolve_path(self, file_path: str) -> str:
        """Resolve a file path relative to the workspace.

        If the path is already absolute, return it as-is.
        If the path is relative and a workspace_path is set,
        resolve it against the workspace directory.

        Args:
            file_path: The file path to resolve

        Returns:
            The resolved absolute path
        """
        from pathlib import Path as _Path

        p = _Path(file_path)
        if p.is_absolute():
            return file_path

        if self.workspace_path:
            return str(_Path(self.workspace_path) / file_path)

        return file_path


@dataclass
class ToolContextBuilder:
    """Builder for creating ToolContext instances with fluent API."""

    _session_id: str = ""
    _message_id: str = ""
    _agent_name: str = ""
    _call_id: Optional[str] = None
    _depth: int = 0
    _parent_call_id: Optional[str] = None
    _workspace_path: Optional[str] = None
    _permission_manager: Optional["PermissionManager"] = None
    _on_abort: Optional[Callable[[], bool]] = None
    _permission_callback: Optional[Callable[["PermissionRequest"], "PermissionResult"]] = None
    _authorization: Optional["Authorization"] = None
    _scrub_env: bool = False

    def authorization(self, authorization: Optional["Authorization"]) -> "ToolContextBuilder":
        """Set the authorization."""
        self._authorization = authorization
        return self

    def scrub_env(self, scrub: bool) -> "ToolContextBuilder":
        """Set whether inherited secrets are scrubbed from subprocess env."""
        self._scrub_env = scrub
        return self

    def session_id(self, session_id: str) -> "ToolContextBuilder":
        """Set the session ID."""
        self._session_id = session_id
        return self

    def message_id(self, message_id: str) -> "ToolContextBuilder":
        """Set the message ID."""
        self._message_id = message_id
        return self

    def agent_name(self, agent_name: str) -> "ToolContextBuilder":
        """Set the agent name."""
        self._agent_name = agent_name
        return self

    def call_id(self, call_id: str) -> "ToolContextBuilder":
        """Set the call ID."""
        self._call_id = call_id
        return self

    def depth(self, depth: int) -> "ToolContextBuilder":
        """Set the depth."""
        self._depth = depth
        return self

    def parent_call_id(self, parent_call_id: str) -> "ToolContextBuilder":
        """Set the parent call ID."""
        self._parent_call_id = parent_call_id
        return self

    def workspace_path(self, workspace_path: str) -> "ToolContextBuilder":
        """Set the workspace path."""
        self._workspace_path = workspace_path
        return self

    def permission_manager(self, manager: "PermissionManager") -> "ToolContextBuilder":
        """Set the permission manager."""
        self._permission_manager = manager
        return self

    def abort_handler(self, handler: Callable[[], bool]) -> "ToolContextBuilder":
        """Set the abort handler."""
        self._on_abort = handler
        return self

    def permission_callback(
        self, callback: Callable[["PermissionRequest"], "PermissionResult"]
    ) -> "ToolContextBuilder":
        """Set the permission callback."""
        self._permission_callback = callback
        return self

    def build(self) -> ToolContext:
        """Build the ToolContext instance."""
        return ToolContext(
            session_id=self._session_id,
            message_id=self._message_id,
            agent_name=self._agent_name,
            call_id=self._call_id,
            depth=self._depth,
            parent_call_id=self._parent_call_id,
            workspace_path=self._workspace_path,
            _permission_manager=self._permission_manager,
            _on_abort=self._on_abort,
            _permission_callback=self._permission_callback,
            authorization=self._authorization,
            scrub_env=self._scrub_env,
        )
