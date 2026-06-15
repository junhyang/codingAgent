"""EditFileAction — surgical partial file editing via search/replace blocks.

Unlike WriteFileAction which overwrites entire files, EditFileAction applies
targeted edits by matching old_string exactly and replacing it with new_string.
This is the preferred way to make small changes to existing files.

Inspired by Claude Code's Edit tool design principles:
- Exact-match replacement prevents accidental overwrites
- Requires reading the file first, ensuring the Agent knows current content
- Supports multiple edits in a single call for efficient batch changes
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from coding_agents.core.actions.base import ActionResult, ActionSchema, BaseAction


class EditFileAction(BaseAction):
    """Action that applies targeted search/replace edits to an existing file.

    Each edit specifies an ``old_string`` to find and a ``new_string`` to
    replace it with. The old_string must match exactly (including whitespace
    and indentation) to ensure the Agent has actually read the file content.
    """

    def schema(self) -> ActionSchema:
        """Return the schema for the edit_file action."""
        return ActionSchema(
            name="edit_file",
            description=(
                "Apply targeted edits to an existing file using exact "
                "search/replace. Prefer this over write_file for modifying "
                "existing files — it only changes the relevant lines."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "The file path to edit.",
                    },
                    "edits": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "old_string": {
                                    "type": "string",
                                    "description": (
                                        "The exact text to find in the file. "
                                        "Must match exactly including whitespace."
                                    ),
                                },
                                "new_string": {
                                    "type": "string",
                                    "description": (
                                        "The replacement text. Use empty string "
                                        "to delete the matched text."
                                    ),
                                },
                            },
                            "required": ["old_string", "new_string"],
                        },
                        "description": (
                            "List of search/replace edits to apply sequentially."
                        ),
                    },
                },
                "required": ["path", "edits"],
            },
        )

    async def execute(self, params: dict[str, Any]) -> ActionResult:
        """Apply targeted edits to the specified file.

        Args:
            params: Dictionary with "path" and "edits" keys.
                "edits" is a list of {old_string, new_string} dicts.

        Returns:
            ActionResult with a summary of applied edits on success.
        """
        path_str = params.get("path")
        edits_raw = params.get("edits")

        if not path_str:
            return ActionResult(
                success=False, output="", error="Missing required parameter: path"
            )
        if edits_raw is None:
            return ActionResult(
                success=False, output="", error="Missing required parameter: edits"
            )

        # Validate and normalize edits
        if not isinstance(edits_raw, list) or len(edits_raw) == 0:
            return ActionResult(
                success=False,
                output="",
                error="'edits' must be a non-empty list of {old_string, new_string} dicts.",
            )

        edits: list[dict[str, str]] = []
        for i, edit in enumerate(edits_raw):
            if not isinstance(edit, dict):
                return ActionResult(
                    success=False,
                    output="",
                    error=f"edit[{i}] must be a dict with 'old_string' and 'new_string'.",
                )
            old = edit.get("old_string")
            new = edit.get("new_string")
            if old is None:
                return ActionResult(
                    success=False,
                    output="",
                    error=f"edit[{i}] missing 'old_string'.",
                )
            # new_string defaults to empty string (deletion)
            edits.append({"old_string": str(old), "new_string": str(new) if new is not None else ""})

        file_path = Path(str(path_str))

        # File must exist — use read_file + write_file for new files
        if not file_path.exists():
            return ActionResult(
                success=False,
                output="",
                error=f"File not found: {path_str}. Use write_file to create new files.",
            )
        if not file_path.is_file():
            return ActionResult(
                success=False,
                output="",
                error=f"Path is not a file: {path_str}",
            )

        try:
            content = file_path.read_text(encoding="utf-8")
        except PermissionError:
            return ActionResult(
                success=False, output="", error=f"Permission denied: {path_str}"
            )
        except OSError as e:
            return ActionResult(
                success=False, output="", error=f"OS error reading file: {e}"
            )

        # Apply edits sequentially
        applied: list[str] = []
        for i, edit in enumerate(edits):
            old_str = edit["old_string"]
            new_str = edit["new_string"]

            # Ensure old_string is unique in the file
            occurrences = content.count(old_str)
            if occurrences == 0:
                return ActionResult(
                    success=False,
                    output="",
                    error=(
                        f"edit[{i}]: old_string not found in file. "
                        f"Make sure to read the file first and copy the exact text."
                    ),
                )
            if occurrences > 1:
                return ActionResult(
                    success=False,
                    output="",
                    error=(
                        f"edit[{i}]: old_string matches {occurrences} locations. "
                        f"Include more surrounding context to make it unique."
                    ),
                )

            content = content.replace(old_str, new_str, 1)
            applied.append(f"edit[{i}]: replaced {len(old_str)} chars")

        # Write back
        try:
            file_path.write_text(content, encoding="utf-8")
        except PermissionError:
            return ActionResult(
                success=False, output="", error=f"Permission denied writing: {path_str}"
            )
        except OSError as e:
            return ActionResult(
                success=False, output="", error=f"OS error writing file: {e}"
            )

        summary = f"Applied {len(applied)} edit(s) to {path_str}: " + "; ".join(applied)
        return ActionResult(success=True, output=summary)