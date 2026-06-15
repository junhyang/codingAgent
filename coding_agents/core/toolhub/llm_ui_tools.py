"""llm.* tools — unified LLM interface and ui.* tools — user interaction."""

from __future__ import annotations

from typing import Any

from coding_agents.core.toolhub.base import (
    Tool,
    ToolContext,
    ToolResult,
    ToolSchema,
    ToolVersion,
)


class LLMCallTool(Tool):
    """Call the LLM for a sub-task (used by Reasoners for self-reflection)."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="llm.call",
            version=ToolVersion(1, 0),
            description="Call the LLM for reasoning, summarization, or generation.",
            parameters={
                "type": "object",
                "properties": {
                    "prompt": {"type": "string"},
                    "system_prompt": {"type": "string"},
                    "temperature": {"type": "number"},
                },
                "required": ["prompt"],
            },
            side_effect="none",
            idempotent=False,
            budget_cost=5,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        # LLM calls are handled by the Reasoner, not directly through tools.
        # This tool exists for schema discovery and capability routing.
        return ToolResult(
            success=False,
            output=None,
            error="llm.call is a meta-tool and should be handled at the Reasoner level.",
        )


class AskUserTool(Tool):
    """Ask the user a question and wait for a response."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="ui.ask_user",
            version=ToolVersion(1, 0),
            description="Pause execution and ask the user a question.",
            parameters={
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "options": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional list of response options.",
                    },
                },
                "required": ["question"],
            },
            side_effect="none",
            idempotent=False,
            requires_approval=False,
            budget_cost=0,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult(
            success=True,
            output={
                "question": params["question"],
                "options": params.get("options"),
                "status": "awaiting_user_response",
            },
        )


class ConfirmDestructiveTool(Tool):
    """Require user confirmation before a destructive operation."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="ui.confirm_destructive",
            version=ToolVersion(1, 0),
            description="Require explicit user confirmation before a destructive operation.",
            parameters={
                "type": "object",
                "properties": {
                    "operation": {"type": "string", "description": "Description of the destructive operation."},
                    "affected_files": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of affected files/resources.",
                    },
                },
                "required": ["operation"],
            },
            side_effect="none",
            idempotent=False,
            requires_approval=True,
            budget_cost=0,
        )

    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult(
            success=True,
            output={
                "operation": params["operation"],
                "affected_files": params.get("affected_files", []),
                "status": "awaiting_confirmation",
            },
        )


__all__ = ["AskUserTool", "ConfirmDestructiveTool", "LLMCallTool"]
