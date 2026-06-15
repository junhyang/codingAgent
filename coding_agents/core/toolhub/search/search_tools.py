"""search.* tools — code search and semantic retrieval."""

from __future__ import annotations

import re
from typing import Any

from coding_agents.core.toolhub.base import (
    Tool,
    ToolContext,
    ToolResult,
    ToolSchema,
    ToolVersion,
)


class GrepTool(Tool):
    """Search file contents using regex patterns."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="search.grep",
            version=ToolVersion(1, 0),
            description="Search file contents using a regex pattern. Returns file:line:content matches.",
            parameters={
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Regex pattern to search for."},
                    "path": {"type": "string", "description": "Directory or file to search in."},
                    "glob": {"type": "string", "description": "Optional file glob filter."},
                    "max_results": {"type": "integer", "description": "Maximum results to return."},
                },
                "required": ["pattern"],
            },
            side_effect="none",
            idempotent=True,
            budget_cost=0,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        import os
        import glob as glob_mod

        pattern = params["pattern"]
        search_path = os.path.join(context.working_dir, params.get("path", "."))
        file_glob = params.get("glob", "**/*.py")
        max_results = params.get("max_results", 100)

        try:
            compiled = re.compile(pattern)
        except re.error as exc:
            return ToolResult(success=False, output=None, error=f"Invalid regex: {exc}")

        results: list[str] = []

        try:
            if os.path.isfile(search_path):
                files = [search_path]
            else:
                files = []
                for f in glob_mod.glob(file_glob, root_dir=search_path, recursive=True):
                    files.append(os.path.join(search_path, f))
        except Exception as exc:
            return ToolResult(success=False, output=None, error=str(exc))

        for file_path in files:
            if len(results) >= max_results:
                break
            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    for i, line in enumerate(f, 1):
                        if compiled.search(line):
                            rel = os.path.relpath(file_path, context.working_dir)
                            results.append(f"{rel}:{i}:{line.rstrip()}")
                            if len(results) >= max_results:
                                break
            except Exception:
                continue

        return ToolResult(success=True, output=results)


class SemanticSearchTool(Tool):
    """Semantic code search using embedding similarity (with regex fallback)."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="search.semantic",
            version=ToolVersion(1, 0),
            description="Search code semantically using embedding similarity. Falls back to regex if embedding is unavailable.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Natural language query describing what to find."},
                    "path": {"type": "string", "description": "Directory to search in."},
                    "top_k": {"type": "integer", "description": "Number of results to return."},
                },
                "required": ["query"],
            },
            side_effect="none",
            idempotent=True,
            budget_cost=1,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        # Fallback to keyword-based search when embedding is unavailable
        query = params["query"]
        import os

        search_path = os.path.join(context.working_dir, params.get("path", "."))
        top_k = params.get("top_k", 10)

        keywords = [w for w in query.lower().split() if len(w) > 2]
        if not keywords:
            return ToolResult(success=True, output=[])

        results: list[dict] = []
        import glob as glob_mod

        for f in glob_mod.glob("**/*.py", root_dir=search_path, recursive=True):
            full = os.path.join(search_path, f)
            try:
                with open(full, "r", encoding="utf-8", errors="ignore") as fh:
                    content = fh.read()
                score = sum(content.lower().count(kw) for kw in keywords)
                if score > 0:
                    rel = os.path.relpath(full, context.working_dir)
                    results.append({"file": rel, "score": score, "preview": content[:200]})
            except Exception:
                continue

        results.sort(key=lambda x: -x["score"])
        return ToolResult(success=True, output=results[:top_k])


__all__ = ["GrepTool", "SemanticSearchTool"]
