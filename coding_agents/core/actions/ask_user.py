"""AskUserAction — pause execution to ask the user for clarification or confirmation.

This is critical for safe, collaborative operation. Rather than guessing
ambiguously specified paths or making potentially destructive changes without
confirmation, the Agent can pause and ask the human operator.

Inspired by Claude Code's approach: always confirm before destructive ops.
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

from coding_agents.core.actions.base import ActionResult, ActionSchema, BaseAction


class AskUserAction(BaseAction):
    """Action that prompts the user for input during agent execution.

    Can operate in two modes:
    - Interactive: reads from stdin when running in CLI mode.
    - Fallback: returns the question as output when no interactive input
      is available (e.g., in HTTP API mode), signaling the orchestrator
      to relay the question to the user.
    """

    def schema(self) -> ActionSchema:
        """Return the schema for the ask_user action."""
        return ActionSchema(
            name="ask_user",
            description=(
                "Ask the user a question and wait for their response. "
                "Use this when you need clarification, confirmation before "
                "a destructive action, or a decision only the user can make."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "The question to ask the user.",
                    },
                    "options": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "Optional list of valid choices for the user. "
                            "If provided, the user must select one."
                        ),
                    },
                },
                "required": ["question"],
            },
        )

    async def execute(self, params: dict[str, Any]) -> ActionResult:
        """Ask the user a question and return their response.

        If running interactively (stdin is a TTY), reads from stdin.
        Otherwise, returns the question as output for the caller to relay.

        Args:
            params: Dictionary with "question" and optional "options".

        Returns:
            ActionResult with the user's answer on success.
        """
        question = params.get("question")
        if not question:
            return ActionResult(
                success=False, output="", error="Missing required parameter: question"
            )

        options = params.get("options")
        if options and not isinstance(options, list):
            return ActionResult(
                success=False, output="", error="'options' must be a list of strings."
            )

        # Build prompt text
        prompt_text = f"\n🤔 {question}"
        if options:
            choice_list = "\n".join(f"  {i+1}. {opt}" for i, opt in enumerate(options))
            prompt_text += f"\n{choice_list}"

        # Try interactive input
        if sys.stdin.isatty():
            try:
                answer = await asyncio.to_thread(
                    self._read_input, f"{prompt_text}\nYour answer: "
                )
                # Validate against options if provided
                if options:
                    answer = answer.strip()
                    # Allow selection by number or text
                    if answer.isdigit() and 1 <= int(answer) <= len(options):
                        answer = options[int(answer) - 1]
                    elif answer not in [str(o) for o in options]:
                        return ActionResult(
                            success=True,
                            output=answer,
                        )
                return ActionResult(success=True, output=answer.strip())
            except (EOFError, KeyboardInterrupt):
                return ActionResult(
                    success=False,
                    output="",
                    error="User cancelled the input request.",
                )
        else:
            # Non-interactive mode — return the question for the caller to relay
            output = prompt_text
            if options:
                output += "\n(Please respond with your choice)"
            return ActionResult(
                success=True,
                output=output,
            )

    @staticmethod
    def _read_input(prompt: str) -> str:
        """Synchronous input helper for use with asyncio.to_thread."""
        return input(prompt)