"""git.* tools — version control operations for the agent."""

from __future__ import annotations

import subprocess
from typing import Any

from coding_agents.core.toolhub.base import (
    Tool,
    ToolContext,
    ToolResult,
    ToolSchema,
    ToolVersion,
)


class GitStatusTool(Tool):
    """Show the working tree status."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="git.status",
            version=ToolVersion(1, 0),
            description="Show the working tree status (git status --porcelain).",
            parameters={
                "type": "object",
                "properties": {},
            },
            side_effect="none",
            idempotent=True,
            budget_cost=0,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        try:
            result = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=context.working_dir,
                capture_output=True,
                text=True,
                timeout=10,
            )
            files = [line[3:].strip() for line in result.stdout.splitlines() if line.strip()]
            return ToolResult(
                success=True,
                output={"files": files, "raw": result.stdout},
            )
        except Exception as exc:
            return ToolResult(success=False, output=None, error=str(exc))


class GitDiffTool(Tool):
    """Show changes in the working tree."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="git.diff",
            version=ToolVersion(1, 0),
            description="Show changes between commits, or working tree vs HEAD.",
            parameters={
                "type": "object",
                "properties": {
                    "staged": {"type": "boolean", "description": "Show staged changes only."},
                },
            },
            side_effect="none",
            idempotent=True,
            budget_cost=0,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        args = ["git", "diff"]
        if params.get("staged"):
            args.append("--staged")
        try:
            result = subprocess.run(
                args,
                cwd=context.working_dir,
                capture_output=True,
                text=True,
                timeout=30,
            )
            return ToolResult(success=True, output=result.stdout[:50000])
        except Exception as exc:
            return ToolResult(success=False, output=None, error=str(exc))


class GitLogTool(Tool):
    """Show commit history."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="git.log",
            version=ToolVersion(1, 0),
            description="Show commit history.",
            parameters={
                "type": "object",
                "properties": {
                    "max_count": {"type": "integer", "description": "Maximum number of commits to show."},
                    "oneline": {"type": "boolean", "description": "Show each commit on one line."},
                },
            },
            side_effect="none",
            idempotent=True,
            budget_cost=0,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        args = ["git", "log"]
        if params.get("oneline", True):
            args.append("--oneline")
        max_count = params.get("max_count", 20)
        args.extend(["-n", str(max_count)])

        try:
            result = subprocess.run(
                args,
                cwd=context.working_dir,
                capture_output=True,
                text=True,
                timeout=10,
            )
            return ToolResult(success=True, output=result.stdout)
        except Exception as exc:
            return ToolResult(success=False, output=None, error=str(exc))


__all__ = ["GitDiffTool", "GitLogTool", "GitStatusTool"]
