"""fs.snapshot_create, fs.snapshot_restore — file system state capture and rollback."""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path
from typing import Any
from uuid import uuid4

from coding_agents.core.toolhub.base import (
    SideEffect,
    Tool,
    ToolContext,
    ToolResult,
    ToolSchema,
    ToolVersion,
)

_SNAPSHOT_DIR = ".cognitive_snapshots"


class SnapshotCreateTool(Tool):
    """Create a file system snapshot for later rollback.

    Records the hash of every file matching the include patterns so that
    any subsequent modifications can be reverted to this state.
    """

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="fs.snapshot_create",
            version=ToolVersion(1, 0),
            description="Create a snapshot of files for future rollback.",
            parameters={
                "type": "object",
                "properties": {
                    "label": {"type": "string", "description": "Human-readable label for this snapshot."},
                    "include": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Glob patterns or directories to include.",
                    },
                },
                "required": ["include"],
            },
            side_effect="none",
            idempotent=True,
            requires_approval=False,
            budget_cost=10,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        label = params.get("label", f"snapshot_{uuid4().hex[:8]}")
        includes: list[str] = params["include"]
        snapshot_id = f"snap_{uuid4().hex[:8]}"

        snapshot_root = os.path.join(context.working_dir, _SNAPSHOT_DIR, snapshot_id)
        os.makedirs(snapshot_root, exist_ok=True)

        files_captured: list[dict[str, str]] = []

        for pattern in includes:
            # Treat as directory if it exists
            candidate = os.path.join(context.working_dir, pattern)
            if os.path.isdir(candidate):
                for root, _dirs, filenames in os.walk(candidate):
                    for fname in filenames:
                        src = os.path.join(root, fname)
                        self._capture_file(context.working_dir, src, snapshot_root, files_captured)
            elif os.path.isfile(candidate):
                self._capture_file(context.working_dir, candidate, snapshot_root, files_captured)
            else:
                # Try as glob
                import glob as glob_mod
                for match in glob_mod.glob(pattern, root_dir=context.working_dir, recursive=True):
                    full = os.path.join(context.working_dir, match)
                    if os.path.isfile(full):
                        self._capture_file(context.working_dir, full, snapshot_root, files_captured)

        # Write manifest
        import json
        manifest_path = os.path.join(snapshot_root, "manifest.json")
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump({"label": label, "id": snapshot_id, "files": files_captured}, f, indent=2)

        return ToolResult(
            success=True,
            output={
                "id": snapshot_id,
                "label": label,
                "files_count": len(files_captured),
            },
        )

    @staticmethod
    def _capture_file(
        working_dir: str,
        src: str,
        snapshot_root: str,
        files_captured: list[dict[str, str]],
    ) -> None:
        rel = os.path.relpath(src, working_dir)
        dst = os.path.join(snapshot_root, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        content = Path(src).read_bytes()
        h = hashlib.sha256(content).hexdigest()
        files_captured.append({"path": rel, "hash": h, "size": len(content)})


class SnapshotRestoreTool(Tool):
    """Restore files to a previously captured snapshot state."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="fs.snapshot_restore",
            version=ToolVersion(1, 0),
            description="Restore files to a previous snapshot state. Requires user approval.",
            parameters={
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "The snapshot ID to restore."},
                },
                "required": ["id"],
            },
            side_effect="write",
            idempotent=True,
            requires_approval=True,
            budget_cost=20,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        snapshot_id = params["id"]
        snapshot_root = os.path.join(context.working_dir, _SNAPSHOT_DIR, snapshot_id)

        if not os.path.isdir(snapshot_root):
            return ToolResult(
                success=False,
                output=None,
                error=f"Snapshot '{snapshot_id}' not found.",
            )

        import json
        manifest_path = os.path.join(snapshot_root, "manifest.json")
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                manifest = json.load(f)
        except Exception as exc:
            return ToolResult(success=False, output=None, error=f"Failed to read manifest: {exc}")

        restored: list[str] = []
        side_effects: list[SideEffect] = []

        for entry in manifest.get("files", []):
            rel = entry["path"]
            src = os.path.join(snapshot_root, rel)
            dst = os.path.join(context.working_dir, rel)

            if os.path.exists(src):
                before_hash = None
                if os.path.exists(dst):
                    before_hash = hashlib.sha256(Path(dst).read_bytes()).hexdigest()

                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
                restored.append(rel)

                side_effects.append(
                    SideEffect(
                        kind="file_write",
                        target=rel,
                        before_hash=before_hash,
                        after_hash=entry.get("hash"),
                        reversible=True,
                    )
                )

        return ToolResult(
            success=True,
            output={"restored_files": restored, "snapshot_id": snapshot_id},
            side_effects=side_effects,
        )


__all__ = ["SnapshotCreateTool", "SnapshotRestoreTool"]
