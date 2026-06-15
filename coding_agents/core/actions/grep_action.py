"""GrepAction — search file contents by regex pattern.

Provides fast content-based code search, complementing GlobAction (which
finds files by name) and SearchCodeAction (which processes files one by one).
GrepAction uses line-oriented matching for speed and returns matches with
file:line:content format similar to ripgrep/grep.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from coding_agents.core.actions.base import ActionResult, ActionSchema, BaseAction


class GrepAction(BaseAction):
    """Action that searches file contents using regex pattern matching."""

    def schema(self) -> ActionSchema:
        """Return the schema for the grep action."""
        return ActionSchema(
            name="grep",
            description=(
                "Search file contents for a regex pattern. Returns matching "
                "lines in file:line:content format. Supports file type filtering."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "pattern": {
                        "type": "string",
                        "description": "Regex pattern to search for in file contents.",
                    },
                    "directory": {
                        "type": "string",
                        "description": "Directory to search in (default: '.').",
                        "default": ".",
                    },
                    "file_glob": {
                        "type": "string",
                        "description": (
                            "Glob pattern for files to search (default: '*.py'). "
                            "Use '**/*.py' for recursive Python files, "
                            "'*.{ts,tsx}' for TypeScript."
                        ),
                        "default": "*.py",
                    },
                    "max_results": {
                        "type": "number",
                        "description": "Maximum number of matches to return (default: 50).",
                        "default": 50,
                    },
                },
                "required": ["pattern"],
            },
        )

    async def execute(self, params: dict[str, Any]) -> ActionResult:
        """Search file contents for the given pattern.

        Args:
            params: Dictionary with "pattern" and optional "directory",
                "file_glob", "max_results".

        Returns:
            ActionResult with matching lines in file:line:content format.
        """
        pattern_str = params.get("pattern")
        if not pattern_str:
            return ActionResult(
                success=False, output="", error="Missing required parameter: pattern"
            )

        directory = str(params.get("directory", "."))
        file_glob = str(params.get("file_glob", "*.py"))
        max_results = params.get("max_results", 50)
        try:
            max_results = int(max_results)
        except (TypeError, ValueError):
            max_results = 50

        try:
            regex = re.compile(str(pattern_str))
        except re.error as e:
            return ActionResult(
                success=False, output="", error=f"Invalid regex pattern: {e}"
            )

        dir_path = Path(directory)
        if not dir_path.exists():
            return ActionResult(
                success=False, output="", error=f"Directory not found: {directory}"
            )
        if not dir_path.is_dir():
            return ActionResult(
                success=False, output="", error=f"Path is not a directory: {directory}"
            )

        matches: list[str] = []
        try:
            for file_path in dir_path.glob(file_glob) if "*" in file_glob else [dir_path / file_glob]:
                # Support recursive glob
                for fp in (dir_path.rglob(file_glob) if "**" in file_glob else [file_path]):
                    if not fp.is_file():
                        continue
                    if len(matches) >= max_results:
                        break
                    try:
                        content = fp.read_text(encoding="utf-8", errors="replace")
                        for line_num, line in enumerate(content.splitlines(), start=1):
                            if regex.search(line):
                                matches.append(f"{fp}:{line_num}: {line}")
                                if len(matches) >= max_results:
                                    break
                    except (PermissionError, OSError):
                        continue
                if len(matches) >= max_results:
                    break
        except OSError as e:
            return ActionResult(
                success=False, output="", error=f"Error searching directory: {e}"
            )

        if not matches:
            return ActionResult(success=True, output="No matches found.")

        header = f"Found {len(matches)} match(es):"
        return ActionResult(success=True, output=header + "\n" + "\n".join(matches))