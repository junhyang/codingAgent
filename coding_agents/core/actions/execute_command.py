"""ExecuteCommandAction — runs a shell command via asyncio subprocess.

Hardened version with:
- Working directory support (cwd parameter)
- Blocked commands list for safety
- Interactive command detection to prevent hanging
- Configurable timeout with longer default
- Output size limits to prevent memory exhaustion
"""

from __future__ import annotations

import asyncio
import shutil
from typing import Any

from coding_agents.core.actions.base import ActionResult, ActionSchema, BaseAction

_DEFAULT_TIMEOUT = 120  # Increased from 30s — builds/tests need more time
_MAX_OUTPUT_BYTES = 1_000_000  # ~1MB output cap to prevent memory exhaustion

# Commands that are inherently interactive and will hang subprocess execution
_INTERACTIVE_COMMANDS = frozenset({
    "vim", "vi", "nano", "emacs", "less", "more", "tail -f",
    "top", "htop", "watch", "screen", "tmux", "ssh",
    "python3", "python", "ipython", "node", "irb", "bash", "sh", "zsh",
    "mysql", "psql", "sqlite3",
})

# Dangerous commands that should be blocked by default
_BLOCKED_COMMANDS = frozenset({
    "rm -rf /", "rm -rf /*", "mkfs", "dd if=/dev/zero",
    ":(){ :|:& };:",  # fork bomb
})


class ExecuteCommandAction(BaseAction):
    """Action that executes a shell command and returns stdout + stderr.

    Safety features:
    - Blocks known dangerous commands
    - Detects interactive commands that would hang the subprocess
    - Enforces output size limits
    - Supports working directory specification
    """

    def schema(self) -> ActionSchema:
        """Return the schema for the execute_command action."""
        return ActionSchema(
            name="execute_command",
            description=(
                "Execute a shell command and return its output (stdout + stderr). "
                "Commands run in a subprocess with a configurable timeout."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The shell command to execute.",
                    },
                    "timeout": {
                        "type": "number",
                        "description": "Timeout in seconds (default: 120).",
                        "default": _DEFAULT_TIMEOUT,
                    },
                    "cwd": {
                        "type": "string",
                        "description": (
                            "Working directory for the command. "
                            "Defaults to the current working directory."
                        ),
                    },
                },
                "required": ["command"],
            },
        )

    async def execute(self, params: dict[str, Any]) -> ActionResult:
        """Execute a shell command and capture its output.

        Args:
            params: Dictionary with "command" and optional "timeout", "cwd".

        Returns:
            ActionResult with combined stdout/stderr on success, or error.
        """
        command = params.get("command")
        if not command:
            return ActionResult(
                success=False, output="", error="Missing required parameter: command"
            )

        command_str = str(command).strip()

        # Security: block known dangerous commands
        command_lower = command_str.lower().strip()
        for blocked in _BLOCKED_COMMANDS:
            if blocked in command_lower:
                return ActionResult(
                    success=False,
                    output="",
                    error=f"Blocked command for safety: '{command_str}'. This operation is not allowed.",
                )

        # Detect interactive commands that would hang
        cmd_parts = command_str.split()
        if cmd_parts:
            base_cmd = cmd_parts[0].rsplit("/", maxsplit=1)[-1]  # Handle paths like /usr/bin/vim
            if base_cmd in _INTERACTIVE_COMMANDS:
                # Allow if it's clearly non-interactive (e.g., "python script.py")
                has_redirect_input = "<" in command_str
                has_script_arg = len(cmd_parts) >= 2 and not cmd_parts[1].startswith("-")
                if not has_script_arg or has_redirect_input:
                    return ActionResult(
                        success=False,
                        output="",
                        error=(
                            f"Interactive command detected: '{base_cmd}'. "
                            "This command requires interactive input and will hang. "
                            "Use non-interactive alternatives (e.g., 'python script.py' "
                            "instead of 'python', 'cat file' instead of 'less file')."
                        ),
                    )

        timeout = params.get("timeout", _DEFAULT_TIMEOUT)
        try:
            timeout = float(timeout)
        except (TypeError, ValueError):
            timeout = float(_DEFAULT_TIMEOUT)

        # Working directory
        cwd = params.get("cwd")
        if cwd:
            cwd = str(cwd)

        try:
            process = await asyncio.create_subprocess_shell(
                command_str,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd,
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    process.communicate(), timeout=timeout
                )
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
                return ActionResult(
                    success=False,
                    output="",
                    error=f"Command timed out after {timeout}s: {command_str}",
                )

            # Output size limiting
            output_parts: list[str] = []
            if stdout:
                stdout_str = stdout.decode("utf-8", errors="replace")
                if len(stdout_str) > _MAX_OUTPUT_BYTES:
                    stdout_str = (
                        stdout_str[:_MAX_OUTPUT_BYTES]
                        + f"\n... [truncated, {len(stdout_str)} total bytes]"
                    )
                output_parts.append(stdout_str)
            if stderr:
                stderr_str = stderr.decode("utf-8", errors="replace")
                if len(stderr_str) > _MAX_OUTPUT_BYTES:
                    stderr_str = (
                        stderr_str[:_MAX_OUTPUT_BYTES]
                        + f"\n... [truncated, {len(stderr_str)} total bytes]"
                    )
                output_parts.append(stderr_str)

            combined_output = "\n".join(output_parts).strip()

            if process.returncode == 0:
                return ActionResult(success=True, output=combined_output)
            else:
                return ActionResult(
                    success=False,
                    output=combined_output,
                    error=f"Command exited with code {process.returncode}",
                )

        except FileNotFoundError:
            return ActionResult(
                success=False,
                output="",
                error=f"Command not found: {cmd_parts[0] if cmd_parts else command_str}",
            )
        except PermissionError:
            return ActionResult(
                success=False,
                output="",
                error=f"Permission denied for command: {command_str}",
            )
        except OSError as e:
            return ActionResult(
                success=False,
                output="",
                error=f"OS error executing command: {e}",
            )
        except Exception as e:  # noqa: BLE001
            return ActionResult(
                success=False, output="", error=f"Unexpected error: {e}"
            )