"""ResearcherAgent — searches the codebase for relevant information.

The Researcher SubAgent has broad read and search access to discover
code, patterns, and documentation across the project.
"""

from __future__ import annotations

from coding_agents.core.agents.base import BaseSubAgent, SubAgentConfig, SubAgentResult
from coding_agents.llm.client import LLMClient

_DEFAULT_SYSTEM_PROMPT = (
    "You are a research agent. Start by using glob to discover relevant files, "
    "then grep and search_code to find specific patterns, and read_file to examine "
    "details. Provide thorough, well-organized findings."
)


class ResearcherAgent(BaseSubAgent):
    """SubAgent that researches the codebase for information.

    Has access to: search_code, read_file, list_directory, glob, grep.
    """

    DEFAULT_CONFIG = SubAgentConfig(
        role="researcher",
        system_prompt=_DEFAULT_SYSTEM_PROMPT,
        allowed_tools=["search_code", "read_file", "list_directory", "glob", "grep"],
        paradigm="react",
    )

    def __init__(
        self,
        llm_client: LLMClient,
        config: SubAgentConfig | None = None,
    ) -> None:
        """Initialize the ResearcherAgent.

        Args:
            llm_client: The LLM client for chat completions.
            config: Optional custom configuration. Uses DEFAULT_CONFIG if None.
        """
        effective_config = config or self.DEFAULT_CONFIG
        super().__init__(effective_config, llm_client)

    async def run(self, task: str, context: str = "") -> SubAgentResult:
        """Research the codebase and report findings.

        Args:
            task: The research task description.
            context: Optional additional context.

        Returns:
            A SubAgentResult with research findings.
        """
        full_task = f"{self._config.system_prompt}\n\nTask: {task}"

        try:
            result = await self._paradigm.run(task=full_task, context=context)
            return SubAgentResult(
                success=True,
                output=result.answer,
                summary=f"Completed research: {task[:100]}",
            )
        except Exception as exc:
            return SubAgentResult(
                success=False,
                output="",
                error=f"Research failed: {exc}",
            )


__all__ = ["ResearcherAgent"]