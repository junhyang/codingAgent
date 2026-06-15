"""Tool Hub — MCP-style tool system with namespaces, versioning, and side-effect budgets.

Replaces the flat 9-action system with 6 namespaces (fs, search, shell, git, llm, ui)
totaling 34 tools. Each tool declares its schema, version, side-effect level,
idempotency, and budget cost. A SideEffectBudget limits destructive operations.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass
class ToolVersion:
    """Semantic version for a tool schema.

    Attributes:
        major: Major version (breaking changes).
        minor: Minor version (backward-compatible additions).
    """

    major: int
    minor: int


@dataclass
class ToolSchema:
    """Structured description of a tool's interface.

    Attributes:
        name: Fully-qualified tool name (e.g. "fs.write_file").
        version: Schema version.
        description: Human-readable description of what the tool does.
        parameters: JSON Schema dict describing accepted parameters.
        side_effect: The tool's side-effect level.
        idempotent: Whether repeated calls with the same params are safe.
        requires_approval: Whether the user must approve before execution.
        budget_cost: Impact on the side-effect budget (1-100).
    """

    name: str
    version: ToolVersion
    description: str
    parameters: dict[str, Any]
    side_effect: Literal["none", "read", "write", "destructive"] = "none"
    idempotent: bool = True
    requires_approval: bool = False
    budget_cost: int = 1


@dataclass
class SideEffect:
    """Record of a single side effect for auditing and rollback.

    Attributes:
        kind: The type of side effect.
        target: The affected resource (file path, command, URL, etc.).
        before_hash: Hash of the resource before the operation (for rollback).
        after_hash: Hash of the resource after the operation.
        reversible: Whether this effect can be rolled back.
    """

    kind: Literal["file_write", "file_delete", "command_run", "network_call", "git_op"]
    target: str
    before_hash: str | None = None
    after_hash: str | None = None
    reversible: bool = False


@dataclass
class ToolResult:
    """Structured result from tool execution.

    Attributes:
        success: Whether the tool completed successfully.
        output: The result data on success.
        error: Error description on failure.
        side_effects: List of recorded side effects.
        duration_ms: Wall-clock execution time in milliseconds.
    """

    success: bool
    output: Any
    error: str | None = None
    side_effects: list[SideEffect] = field(default_factory=list)
    duration_ms: int = 0


@dataclass
class ToolContext:
    """Execution context passed to every tool invocation.

    Attributes:
        session_id: The current session identifier.
        step_id: The current PlanStep identifier.
        working_dir: The project root directory.
        user_id: Optional user identifier for personalization.
    """

    session_id: str
    step_id: str
    working_dir: str
    user_id: str | None = None


@dataclass
class SideEffectBudget:
    """Budget that limits destructive side effects per session.

    Each tool invocation deducts from the relevant category. When a
    category reaches zero, further operations in that category are denied.

    Attributes:
        file_writes: Max file write operations.
        file_deletes: Max file delete operations.
        command_runs: Max command executions.
        background_processes: Max concurrent background processes.
        network_calls: Max network/API calls.
        git_pushes: Max git push operations (0 = completely forbidden).
    """

    file_writes: int = 50
    file_deletes: int = 5
    command_runs: int = 30
    background_processes: int = 3
    network_calls: int = 20
    git_pushes: int = 0


class Tool(ABC):
    """Abstract base class for all tools in the Tool Hub.

    Subclasses must implement ``schema`` to declare their interface and
    ``execute`` to perform the tool logic.
    """

    @property
    @abstractmethod
    def schema(self) -> ToolSchema:
        """Return the structured schema for this tool."""

    @abstractmethod
    async def execute(self, params: dict[str, Any], context: ToolContext) -> ToolResult:
        """Execute the tool with the given parameters and context.

        Implementations must never raise exceptions — errors are returned
        as ``ToolResult(success=False, output=None, error=<description>)``.
        """


class ToolHub:
    """Central tool registry organized by namespace.

    Tools are registered with fully-qualified names (e.g. "fs.read_file")
    and can be queried by namespace, by capability, or individually.

    Attributes:
        _tools: Mapping of tool name to Tool instance.
        _by_namespace: Mapping of namespace to set of tool names.
        _by_capability: Mapping of capability string to set of tool names.
    """

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}
        self._by_namespace: dict[str, set[str]] = defaultdict(set)
        self._by_capability: dict[str, set[str]] = defaultdict(set)

    def register(self, tool: Tool) -> None:
        """Register a tool in the hub.

        The tool's name must include a namespace prefix (e.g. "fs.read_file").

        Args:
            tool: The tool instance to register.

        Raises:
            ValueError: If the tool name has no namespace prefix.
        """
        name = tool.schema.name
        if "." not in name:
            raise ValueError(f"Tool name '{name}' must include a namespace prefix (e.g. 'fs.read_file')")

        namespace = name.split(".")[0]
        self._tools[name] = tool
        self._by_namespace[namespace].add(name)

    def get(self, name: str) -> Tool | None:
        """Look up a tool by its fully-qualified name.

        Args:
            name: The tool name (e.g. "fs.read_file").

        Returns:
            The Tool instance if found, None otherwise.
        """
        return self._tools.get(name)

    def list_namespaces(self) -> list[str]:
        """Return all registered namespaces."""
        return sorted(self._by_namespace.keys())

    def list_tools(self, namespace: str | None = None) -> list[ToolSchema]:
        """Return schemas for all tools, optionally filtered by namespace.

        Args:
            namespace: Optional namespace filter (e.g. "fs").

        Returns:
            A list of ToolSchema instances.
        """
        if namespace is not None:
            names = self._by_namespace.get(namespace, set())
        else:
            names = set(self._tools.keys())

        return [self._tools[n].schema for n in sorted(names)]

    def bind(self, capabilities: list[str]) -> list[ToolSchema]:
        """Return tool schemas that satisfy the given capabilities.

        This is the primary API for Reasoners — they declare what
        capabilities they need, and the ToolHub returns the tool subset.

        Args:
            capabilities: List of capability strings (e.g. ["fs.write", "shell.run"]).

        Returns:
            A list of ToolSchema instances matching the capabilities.
        """
        names: set[str] = set()
        for cap in capabilities:
            names.update(self._by_capability.get(cap, set()))
        return [self._tools[n].schema for n in sorted(names)]

    def link_capability(self, tool_name: str, capability: str) -> None:
        """Associate a tool with a capability string for routing.

        Args:
            tool_name: The fully-qualified tool name.
            capability: The capability string (e.g. "fs.write").
        """
        self._by_capability[capability].add(tool_name)


__all__ = [
    "SideEffect",
    "SideEffectBudget",
    "Tool",
    "ToolContext",
    "ToolHub",
    "ToolResult",
    "ToolSchema",
    "ToolVersion",
]
