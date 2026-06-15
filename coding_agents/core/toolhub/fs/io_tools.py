"""fs.read_file, fs.read_range, fs.write_file, fs.glob, fs.list_dir tools."""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from coding_agents.core.toolhub.base import (
    SideEffect,
    Tool,
    ToolContext,
    ToolResult,
    ToolSchema,
    ToolVersion,
)


class ReadFileTool(Tool):
    """Read the full contents of a file."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="fs.read_file",
            version=ToolVersion(1, 0),
            description="Read the full contents of a file at the given path.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Absolute or relative file path."},
                },
                "required": ["path"],
            },
            side_effect="none",
            idempotent=True,
            budget_cost=0,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        file_path = params["path"]
        full_path = os.path.join(context.working_dir, file_path)
        try:
            content = Path(full_path).read_text(encoding="utf-8")
            return ToolResult(success=True, output=content, duration_ms=0)
        except FileNotFoundError:
            return ToolResult(success=False, output=None, error=f"File not found: {file_path}")
        except Exception as exc:
            return ToolResult(success=False, output=None, error=str(exc))


class ReadRangeTool(Tool):
    """Read a specific range of lines from a file."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="fs.read_range",
            version=ToolVersion(1, 0),
            description="Read a range of lines from a file.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "start_line": {"type": "integer", "description": "1-based start line."},
                    "end_line": {"type": "integer", "description": "1-based end line (inclusive)."},
                },
                "required": ["path", "start_line", "end_line"],
            },
            side_effect="none",
            idempotent=True,
            budget_cost=0,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        file_path = params["path"]
        full_path = os.path.join(context.working_dir, file_path)
        try:
            lines = Path(full_path).read_text(encoding="utf-8").splitlines()
            start = max(0, params["start_line"] - 1)
            end = min(len(lines), params["end_line"])
            content = "\n".join(lines[start:end])
            return ToolResult(success=True, output=content)
        except FileNotFoundError:
            return ToolResult(success=False, output=None, error=f"File not found: {file_path}")
        except Exception as exc:
            return ToolResult(success=False, output=None, error=str(exc))


class WriteFileTool(Tool):
    """Write content to a file, creating parent directories as needed."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="fs.write_file",
            version=ToolVersion(1, 0),
            description="Write content to a file. Creates parent directories if they don't exist.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string", "description": "The content to write."},
                },
                "required": ["path", "content"],
            },
            side_effect="write",
            idempotent=False,
            budget_cost=5,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        file_path = params["path"]
        content = params["content"]
        full_path = os.path.join(context.working_dir, file_path)

        # Capture before-hash for rollback
        before_hash = None
        if os.path.exists(full_path):
            before_hash = hashlib.sha256(
                Path(full_path).read_bytes()
            ).hexdigest()

        try:
            Path(full_path).parent.mkdir(parents=True, exist_ok=True)
            Path(full_path).write_text(content, encoding="utf-8")
            after_hash = hashlib.sha256(content.encode()).hexdigest()

            return ToolResult(
                success=True,
                output={"path": file_path, "bytes_written": len(content.encode())},
                side_effects=[
                    SideEffect(
                        kind="file_write",
                        target=file_path,
                        before_hash=before_hash,
                        after_hash=after_hash,
                        reversible=before_hash is not None,
                    )
                ],
            )
        except Exception as exc:
            return ToolResult(success=False, output=None, error=str(exc))


class GlobTool(Tool):
    """Find files matching a glob pattern."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="fs.glob",
            version=ToolVersion(1, 0),
            description="Find files matching a glob pattern.",
            parameters={
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Glob pattern (e.g. 'src/**/*.py')."},
                    "path": {"type": "string", "description": "Base directory for search."},
                },
                "required": ["pattern"],
            },
            side_effect="none",
            idempotent=True,
            budget_cost=0,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        pattern = params["pattern"]
        base = os.path.join(context.working_dir, params.get("path", "."))
        try:
            import glob as glob_mod
            matches = glob_mod.glob(pattern, root_dir=base, recursive=True)
            return ToolResult(success=True, output=sorted(matches))
        except Exception as exc:
            return ToolResult(success=False, output=None, error=str(exc))


class ListDirTool(Tool):
    """List contents of a directory."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="fs.list_dir",
            version=ToolVersion(1, 0),
            description="List files and directories in a given path.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Directory path to list."},
                    "recursive": {"type": "boolean", "description": "Whether to list recursively."},
                },
                "required": ["path"],
            },
            side_effect="none",
            idempotent=True,
            budget_cost=0,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        dir_path = os.path.join(context.working_dir, params["path"])
        recursive = params.get("recursive", False)
        try:
            if recursive:
                results: list[str] = []
                for root, dirs, files in os.walk(dir_path):
                    rel = os.path.relpath(root, dir_path)
                    if rel == ".":
                        rel = ""
                    for f in files:
                        results.append(os.path.join(rel, f) if rel else f)
                return ToolResult(success=True, output=sorted(results))
            else:
                entries = []
                for entry in os.listdir(dir_path):
                    full = os.path.join(dir_path, entry)
                    entry_type = "dir" if os.path.isdir(full) else "file"
                    entries.append({"name": entry, "type": entry_type})
                return ToolResult(success=True, output=entries)
        except FileNotFoundError:
            return ToolResult(success=False, output=None, error=f"Directory not found: {params['path']}")
        except Exception as exc:
            return ToolResult(success=False, output=None, error=str(exc))


class StatTool(Tool):
    """Get file metadata."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="fs.stat",
            version=ToolVersion(1, 0),
            description="Get file size, modification time, and other metadata.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                },
                "required": ["path"],
            },
            side_effect="none",
            idempotent=True,
            budget_cost=0,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        full_path = os.path.join(context.working_dir, params["path"])
        try:
            st = os.stat(full_path)
            return ToolResult(
                success=True,
                output={
                    "size_bytes": st.st_size,
                    "modified": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
                    "is_dir": os.path.isdir(full_path),
                    "is_file": os.path.isfile(full_path),
                },
            )
        except FileNotFoundError:
            return ToolResult(success=False, output=None, error=f"File not found: {params['path']}")
        except Exception as exc:
            return ToolResult(success=False, output=None, error=str(exc))


__all__ = [
    "GlobTool",
    "ListDirTool",
    "ReadFileTool",
    "ReadRangeTool",
    "StatTool",
    "WriteFileTool",
]
