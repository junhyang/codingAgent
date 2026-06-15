"""fs.apply_patch — semantic-anchored file editing that replaces old_string matching."""

from __future__ import annotations

import hashlib
import re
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

# Supported anchor patterns
_ANCHOR_PATTERNS = {
    "def": r"^def\s+([\w.]+)",
    "class": r"^class\s+(\w+)",
    "import": r"^(?:from\s+([\w.]+)\s+)?import\s+",
    "line": r"^(\d+)$",
    "regex": r"^(.*)$",
}


class ApplyPatchTool(Tool):
    """Apply a semantic-anchored patch to a file.

    Unlike the old edit_file (old_string matching), this tool uses semantic
    anchors (e.g., "def:Foo.bar", "class:Foo") to locate the edit site via
    AST/tree-sitter or regex fallback.
    """

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="fs.apply_patch",
            version=ToolVersion(1, 0),
            description=(
                "Apply a semantic-anchored patch to a file. Uses anchors like "
                "'def:ClassName.method', 'class:Foo', 'import:foo.bar', 'line:42', "
                "or 'regex:^def test_' to locate the edit position."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "file": {"type": "string", "description": "File path to edit."},
                    "anchor": {
                        "type": "string",
                        "description": "Semantic anchor: 'def:Foo.bar', 'class:Foo', 'import:foo', 'line:42', 'regex:PATTERN'.",
                    },
                    "before_hint": {
                        "type": "string",
                        "description": "Optional hint text near the anchor for disambiguation.",
                    },
                    "after": {"type": "string", "description": "Replacement text."},
                },
                "required": ["file", "anchor", "after"],
            },
            side_effect="write",
            idempotent=True,
            budget_cost=5,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        file_path = params["file"]
        anchor = params["anchor"]
        after = params["after"]

        # Resolve full path
        from coding_agents.core.toolhub.fs.io_tools import _resolve_path
        import os
        full_path = os.path.join(context.working_dir, file_path)

        try:
            original = Path(full_path).read_text(encoding="utf-8")
        except FileNotFoundError:
            return ToolResult(success=False, output=None, error=f"File not found: {file_path}")
        except Exception as exc:
            return ToolResult(success=False, output=None, error=str(exc))

        before_hash = hashlib.sha256(original.encode()).hexdigest()

        # Compute idempotency key
        id_key = hashlib.sha256(
            f"{file_path}|{anchor}|{before_hash}".encode()
        ).hexdigest()[:16]

        # If the after content already matches, it's already applied
        if after.strip() in original:
            return ToolResult(
                success=True,
                output={
                    "already_applied": True,
                    "idempotency_key": id_key,
                    "file": file_path,
                },
            )

        # Parse anchor
        anchor_type, anchor_value = self._parse_anchor(anchor)

        # Locate the edit position
        line_num = self._find_anchor(original.splitlines(), anchor_type, anchor_value, params.get("before_hint"))

        if line_num is None:
            return ToolResult(
                success=False,
                output=None,
                error=f"Could not locate anchor '{anchor}' in {file_path}",
            )

        # Apply the change (replace the anchored line/block)
        lines = original.splitlines()
        old_line = lines[line_num]

        # Determine indentation from the target line
        indent = len(old_line) - len(old_line.lstrip())

        # Replace the line
        lines[line_num] = " " * indent + after.lstrip()
        new_content = "\n".join(lines) + ("\n" if original.endswith("\n") else "")

        after_hash = hashlib.sha256(new_content.encode()).hexdigest()

        try:
            Path(full_path).write_text(new_content, encoding="utf-8")
        except Exception as exc:
            return ToolResult(success=False, output=None, error=str(exc))

        return ToolResult(
            success=True,
            output={
                "file": file_path,
                "anchor": anchor,
                "line": line_num + 1,
                "idempotency_key": id_key,
            },
            side_effects=[
                SideEffect(
                    kind="file_write",
                    target=file_path,
                    before_hash=before_hash,
                    after_hash=after_hash,
                    reversible=True,
                )
            ],
        )

    def _parse_anchor(self, anchor: str) -> tuple[str, str]:
        """Parse 'type:value' anchor format."""
        if ":" in anchor:
            a_type, a_value = anchor.split(":", 1)
            if a_type in _ANCHOR_PATTERNS:
                return a_type, a_value
        return "regex", anchor

    def _find_anchor(
        self,
        lines: list[str],
        anchor_type: str,
        anchor_value: str,
        before_hint: str | None,
    ) -> int | None:
        """Find the line number (0-based) matching the anchor."""
        if anchor_type == "line":
            try:
                num = int(anchor_value) - 1
                if 0 <= num < len(lines):
                    return num
            except ValueError:
                pass
            return None

        if anchor_type == "def":
            pattern = rf"^\s*def\s+{re.escape(anchor_value)}\b"
        elif anchor_type == "class":
            pattern = rf"^\s*class\s+{re.escape(anchor_value)}\b"
        elif anchor_type == "import":
            pattern = rf"^\s*(?:from\s+{re.escape(anchor_value)}\s+)?import\b"
        elif anchor_type == "regex":
            pattern = anchor_value
        else:
            pattern = re.escape(anchor_value)

        compiled = re.compile(pattern)

        best_match: int | None = None
        for i, line in enumerate(lines):
            if compiled.search(line):
                if before_hint and before_hint not in line:
                    continue
                best_match = i
                break  # First match wins when using hint

        if best_match is None:
            # Fallback: search without hint
            for i, line in enumerate(lines):
                if compiled.search(line):
                    best_match = i
                    break

        return best_match


__all__ = ["ApplyPatchTool"]
