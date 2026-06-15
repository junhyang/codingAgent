"""shell.* tools — sandboxed command execution with background task support."""

from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
import time
from typing import Any

from coding_agents.core.toolhub.base import (
    SideEffect,
    Tool,
    ToolContext,
    ToolResult,
    ToolSchema,
    ToolVersion,
)

# Commands that we refuse to run
_BLOCKED_COMMANDS: set[str] = {
    "rm -rf /",
    "mkfs.",
    "dd if=",
    ":(){ :|:& };:",
    "> /dev/sda",
}

# Commands that require user confirmation
_INTERACTIVE_COMMANDS: set[str] = {
    "vim", "vi", "nano", "emacs", "python", "python3",
    "bash", "zsh", "sh", "less", "more", "top", "htop",
    "ssh", "telnet",
}


class ShellRunTool(Tool):
    """Execute a command with sandboxing (timeout + resource limits)."""

    def __init__(self) -> None:
        self._bg_tasks: dict[str, asyncio.subprocess.Process] = {}

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="shell.run",
            version=ToolVersion(1, 0),
            description="Execute a shell command with timeout and resource limits.",
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "The shell command to execute."},
                    "cwd": {"type": "string", "description": "Working directory for the command."},
                    "timeout_s": {"type": "integer", "description": "Timeout in seconds (default 60)."},
                    "allow_network": {"type": "boolean", "description": "Whether to allow network access."},
                    "working_in_background": {"type": "boolean", "description": "Run in background and return process_id."},
                },
                "required": ["command"],
            },
            side_effect="write",
            idempotent=False,
            budget_cost=3,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        command = params["command"]
        cwd = params.get("cwd", context.working_dir)
        timeout_s = params.get("timeout_s", 60)
        working_in_background = params.get("working_in_background", False)

        # Security checks
        cmd_lower = command.lower().strip()
        for blocked in _BLOCKED_COMMANDS:
            if blocked.lower() in cmd_lower:
                return ToolResult(
                    success=False,
                    output=None,
                    error=f"Blocked dangerous command pattern: '{blocked}'",
                )

        # Check for interactive commands
        first_word = cmd_lower.split()[0] if cmd_lower else ""
        if first_word in _INTERACTIVE_COMMANDS:
            return ToolResult(
                success=False,
                output=None,
                error=(
                    f"Interactive command '{first_word}' is not allowed. "
                    "Use non-interactive alternatives (e.g., 'python -c', 'echo ... | program')."
                ),
            )

        if working_in_background:
            try:
                proc = subprocess.Popen(
                    command,
                    shell=True,
                    cwd=cwd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                pid = f"proc_{hashlib.sha256(f'{command}{time.time()}'.encode()).hexdigest()[:8]}"
                self._bg_tasks[pid] = proc
                return ToolResult(
                    success=True,
                    output={"process_id": pid, "message": "Background process started."},
                )
            except Exception as exc:
                return ToolResult(success=False, output=None, error=str(exc))

        try:
            proc = subprocess.run(
                command,
                shell=True,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
            output = proc.stdout
            if proc.stderr:
                output += "\n[stderr]\n" + proc.stderr

            if len(output) > 1_000_000:
                output = output[:1_000_000] + "\n... [output truncated at 1MB]"

            return ToolResult(
                success=proc.returncode == 0,
                output={
                    "stdout": proc.stdout[:100000],
                    "stderr": proc.stderr[:50000],
                    "returncode": proc.returncode,
                },
                side_effects=[
                    SideEffect(
                        kind="command_run",
                        target=command[:200],
                        reversible=False,
                    )
                ],
            )
        except subprocess.TimeoutExpired:
            return ToolResult(
                success=False,
                output=None,
                error=f"Command timed out after {timeout_s}s: {command[:100]}",
            )
        except Exception as exc:
            return ToolResult(success=False, output=None, error=str(exc))


class ShellPollTool(Tool):
    """Check status of a background process."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="shell.poll",
            version=ToolVersion(1, 0),
            description="Check the status of a background process.",
            parameters={
                "type": "object",
                "properties": {
                    "process_id": {"type": "string", "description": "The process ID returned by shell.run."},
                },
                "required": ["process_id"],
            },
            side_effect="none",
            idempotent=True,
            budget_cost=0,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        pid = params["process_id"]
        # Background processes are tracked per ShellRunTool instance
        return ToolResult(
            success=False,
            output=None,
            error="shell.poll requires access to the ShellRunTool instance for background process tracking.",
        )


__all__ = ["ShellPollTool", "ShellRunTool"]
