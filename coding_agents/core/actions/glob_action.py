"""GlobAction — find files by name pattern using glob matching.

Unlike SearchCodeAction which searches file contents, GlobAction finds files
by their name/path patterns. This is essential for navigating unfamiliar
codebases where you need to discover what files exist before reading them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from coding_agents.core.actions.base import ActionResult, ActionSchema, BaseAction


class GlobAction(BaseAction):
    """Action that finds files matching a glob pattern in a directory."""

    def schema(self) -> ActionSchema:
        """Return the schema for the glob action."""
        return ActionSchema(
            name="glob",
            description=(
                "Find files matching a glob pattern (e.g. '**/*.py', 'src/**/*.ts'). "
                "Returns relative paths sorted by modification time."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "pattern": {
                        "type": "string",
                        "description": (
                            "Glob pattern to match files against. "
                            "Examples: '**/*.py', 'src/**/*.ts', '*.md'"
                        ),
                    },
                    "directory": {
                        "type": "string",
                        "description": "Base directory to search in (default: '.').",
                        "default": ".",
                    },
                    "max_results": {
                        "type": "number",
                        "description": "Maximum number of results to return (default: 100).",
                        "default": 100,
                    },
                },
                "required": ["pattern"],
            },
        )

    async def execute(self, params: dict[str, Any]) -> ActionResult:
        """Find files matching the glob pattern.

        Args:
            params: Dictionary with "pattern" and optional "directory", "max_results".

        Returns:
            ActionResult with matching file paths.
        """
        pattern = params.get("pattern")
        if not pattern:
            return ActionResult(
                success=False, output="", error="Missing required parameter: pattern"
            )

        directory = str(params.get("directory", "."))
        max_results = params.get("max_results", 100)
        try:
            max_results = int(max_results)
        except (TypeError, ValueError):
            max_results = 100

        dir_path = Path(directory)
        if not dir_path.exists():
            return ActionResult(
                success=False, output="", error=f"Directory not found: {directory}"
            )
        if not dir_path.is_dir():
            return ActionResult(
                success=False, output="", error=f"Path is not a directory: {directory}"
            )

        try:
            matches = sorted(
                dir_path.glob(str(pattern)),
                key=lambda p: p.stat().st_mtime if p.is_file() else 0,
                reverse=True,
            )
            file_matches = [p for p in matches if p.is_file()][:max_results]
        except OSError as e:
            return ActionResult(
                success=False, output="", error=f"OS error during glob: {e}"
            )

        if not file_matches:
            return ActionResult(success=True, output="No files matched the pattern.")

        # Return relative paths when possible
        lines: list[str] = []
        for f in file_matches:
            try:
                lines.append(str(f.relative_to(dir_path)) if directory == "." else str(f))
            except ValueError:
                lines.append(str(f))

        return ActionResult(success=True, output="\n".join(lines))