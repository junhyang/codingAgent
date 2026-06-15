"""ReAct paradigm: Thought → Action → Observation loop.

This version uses the OpenAI function calling / tool_use API for reliable,
structured tool invocation instead of brittle JSON-in-text parsing.
"""

from __future__ import annotations

from typing import Any

from coding_agents.core.actions.registry import ActionRegistry
from coding_agents.core.paradigms.base import BaseParadigm, ParadigmResult
from coding_agents.llm.client import ChatMessage, LLMClient

_MAX_ITERATIONS = 20


def _build_tools_schema(action_registry: ActionRegistry) -> list[dict[str, Any]]:
    """Build OpenAI function calling tool schemas from the action registry.

    Each registered action's ``ActionSchema`` is converted to the format
    expected by the OpenAI Chat Completions API ``tools`` parameter.
    """
    schemas = action_registry.list_schemas()
    tools: list[dict[str, Any]] = []
    for schema in schemas:
        tools.append({
            "type": "function",
            "function": {
                "name": schema.name,
                "description": schema.description,
                "parameters": schema.parameters,
            },
        })
    return tools


_SYSTEM_PROMPT = """\
You are a helpful AI coding assistant. You solve tasks by reasoning step by step \
and using the provided tools when needed.

When you need to perform an action (read a file, write code, search, etc.), use \
the appropriate tool. After receiving the tool result, reason about what it means \
and decide your next step.

When you have enough information to answer the user's question, provide your \
final answer directly — do not wrap it in JSON or quote marks.
"""


class ReActParadigm(BaseParadigm):
    """ReAct paradigm using OpenAI function calling for tool invocation.

    Instead of parsing free-form JSON from LLM output, this version uses
    the OpenAI ``tools`` / ``tool_choice`` API so the model returns
    structured tool calls natively. This eliminates the fragile regex-based
    JSON parsing and produces reliable, structured interactions.
    """

    def __init__(
        self, llm_client: LLMClient, action_registry: ActionRegistry
    ) -> None:
        """Initialize the ReAct paradigm.

        Args:
            llm_client: The LLM client for chat completions.
            action_registry: Registry of executable actions.
        """
        super().__init__(llm_client, action_registry)
        self._max_iterations = _MAX_ITERATIONS
        self._tools_schema = _build_tools_schema(action_registry)

    async def run(self, task: str, context: str = "") -> ParadigmResult:
        """Execute the ReAct loop using native function calling.

        Args:
            task: The user task or question to solve.
            context: Optional additional context to include.

        Returns:
            A ParadigmResult with the final answer, reasoning trace,
            and number of iterations performed.
        """
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": _SYSTEM_PROMPT},
        ]

        user_content = f"Task: {task}"
        if context:
            user_content = f"Context:\n{context}\n\n{user_content}"
        messages.append({"role": "user", "content": user_content})

        reasoning_trace: list[dict[str, Any]] = []
        iterations = 0
        has_tools = len(self._tools_schema) > 0

        for _ in range(self._max_iterations):
            iterations += 1

            # Call LLM with or without tools
            if has_tools:
                response = await self._llm_client.invoke_with_tools(
                    messages=messages,
                    tools=self._tools_schema,
                )
            else:
                response = await self._llm_client.invoke(
                    [ChatMessage(role=m["role"], content=str(m.get("content", ""))) for m in messages]
                )
                # No tools — treat the entire response as the final answer
                reasoning_trace.append({"type": "thought", "content": response.strip()})
                return ParadigmResult(
                    answer=response.strip(),
                    reasoning_trace=reasoning_trace,
                    iterations=iterations,
                )

            # Process the response
            message = response
            finish_reason = message.get("finish_reason", "stop")
            tool_calls = message.get("tool_calls", [])
            content = message.get("content", "")

            # Add assistant message to history
            assistant_msg: dict[str, Any] = {"role": "assistant"}
            if content:
                assistant_msg["content"] = content
            if tool_calls:
                assistant_msg["tool_calls"] = tool_calls
            messages.append(assistant_msg)

            # Record any text content as a thought
            if content and content.strip():
                reasoning_trace.append({"type": "thought", "content": content.strip()})

            # If no tool calls, we have the final answer
            if not tool_calls:
                answer = content.strip() if content else "No response generated."
                return ParadigmResult(
                    answer=answer,
                    reasoning_trace=reasoning_trace,
                    iterations=iterations,
                )

            # Execute each tool call
            for tc in tool_calls:
                func_name = tc.get("function", {}).get("name", "")
                func_args_str = tc.get("function", {}).get("arguments", "{}")
                tool_call_id = tc.get("id", func_name)

                # Parse arguments
                import json
                try:
                    func_args = json.loads(func_args_str) if isinstance(func_args_str, str) else func_args_str
                except json.JSONDecodeError:
                    func_args = {}

                reasoning_trace.append({
                    "type": "action",
                    "content": {"action": func_name, "params": func_args},
                })

                # Execute the action
                action = self._action_registry.get(func_name)
                if action is not None:
                    result = await action.execute(func_args)
                    observation = result.output if result.success else f"Error: {result.error}"
                else:
                    observation = f"Error: Unknown action '{func_name}'"

                reasoning_trace.append({"type": "observation", "content": observation})

                # Add tool result to conversation
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call_id,
                    "content": observation,
                })

        # Max iterations reached
        return ParadigmResult(
            answer="Maximum iterations reached without a final answer.",
            reasoning_trace=reasoning_trace,
            iterations=iterations,
        )


__all__ = ["ReActParadigm"]