"""New reasoning paradigms: Tree-of-Thought, Adversarial Verification, Self-Consistency.

Extends the original 3 paradigms (ReAct, Plan-and-Solve, Reflection) with 3 new
strategies that enable deeper reasoning for complex tasks.
"""

from __future__ import annotations

import asyncio
from typing import Any

from coding_agents.core.actions.registry import ActionRegistry
from coding_agents.core.paradigms.base import BaseParadigm, ParadigmResult
from coding_agents.llm.client import LLMClient


class TreeOfThoughtParadigm(BaseParadigm):
    """Tree-of-Thought: generate K candidates, score them, expand top-N, repeat.

    Suitable for design problems where multiple approaches should be evaluated
    before committing to one.
    """

    def __init__(
        self,
        llm_client: LLMClient,
        action_registry: ActionRegistry,
        branches: int = 5,
        depth: int = 2,
        top_n: int = 2,
    ) -> None:
        super().__init__(llm_client, action_registry)
        self._branches = branches
        self._depth = depth
        self._top_n = top_n

    async def run(self, task: str, context: str = "") -> ParadigmResult:
        trace: list[dict[str, Any]] = [
            {"type": "thought", "content": f"ToT: generating {self._branches} candidates..."}
        ]

        # Phase 1: Generate K candidates in parallel
        gen_prompt = (
            f"Task: {task}\n\nContext: {context}\n\n"
            f"Generate {self._branches} different candidate solutions. "
            f"Output each candidate on a new line prefixed with 'CANDIDATE:'."
        )
        gen_response = await self._llm_client.invoke(
            [{"role": "user", "content": gen_prompt}]
        )
        candidates = [
            line.replace("CANDIDATE:", "").strip()
            for line in gen_response.splitlines()
            if line.strip().startswith("CANDIDATE:")
        ]
        if not candidates:
            candidates = [gen_response[:500]]

        trace.append({
            "type": "thought",
            "content": f"Generated {len(candidates)} candidates.",
        })

        # Phase 2: Score candidates
        score_prompts = [
            (
                f"Rate this candidate solution on a scale of 1-10 for feasibility, "
                f"completeness, and correctness. Output only the number.\n\n"
                f"Task: {task}\n\nCandidate: {c}"
            )
            for c in candidates[:self._branches]
        ]
        score_responses = await asyncio.gather(*[
            self._llm_client.invoke([{"role": "user", "content": sp}])
            for sp in score_prompts
        ])

        scores: list[float] = []
        for resp in score_responses:
            try:
                scores.append(float(resp.strip()) / 10.0)
            except ValueError:
                scores.append(0.5)

        # Phase 3: Select top-N and expand
        ranked = sorted(
            zip(candidates, scores), key=lambda x: -x[1]
        )[:self._top_n]

        trace.append({
            "type": "thought",
            "content": f"Top {len(ranked)} candidates selected for expansion.",
        })

        # Phase 4: Expand top candidates
        expansions = []
        for candidate, score in ranked:
            expand_prompt = (
                f"Expand this solution with concrete steps and details:\n\n"
                f"Task: {task}\n\nCandidate: {candidate}\n\n"
                f"Provide a detailed step-by-step plan."
            )
            expanded = await self._llm_client.invoke(
                [{"role": "user", "content": expand_prompt}]
            )
            expansions.append((candidate, score, expanded))

        # Phase 5: Select the best expansion
        best = max(expansions, key=lambda x: x[1])
        answer = (
            f"**Best Solution** (score: {best[1]:.1f}/1.0)\n\n"
            f"{best[2]}\n\n"
            f"**All Candidates Considered:**\n"
            + "\n".join(f"- [{s:.1f}] {c[:100]}..." for c, s in ranked)
        )

        return ParadigmResult(answer=answer, reasoning_trace=trace, iterations=self._branches + self._top_n + 1)


class AdversarialVerificationParadigm(BaseParadigm):
    """Adversarial Verification: generate → attack → fix → re-attack → finalize.

    Suitable for security-sensitive code, SQL generation, and safety-critical tasks.
    """

    def __init__(
        self,
        llm_client: LLMClient,
        action_registry: ActionRegistry,
        rounds: int = 2,
    ) -> None:
        super().__init__(llm_client, action_registry)
        self._rounds = rounds

    async def run(self, task: str, context: str = "") -> ParadigmResult:
        trace: list[dict[str, Any]] = []

        # Step 1: Generate initial solution
        trace.append({"type": "thought", "content": "Generating initial solution..."})
        draft = await self._llm_client.invoke([
            {"role": "system", "content": "You are an expert developer. Produce a complete, correct solution."},
            {"role": "user", "content": f"Task: {task}\n\nContext: {context}"},
        ])

        current = draft
        for round_num in range(self._rounds):
            # Step 2: Adversarial attack
            trace.append({
                "type": "thought",
                "content": f"Round {round_num + 1}: Attacking solution...",
            })
            attack_prompt = (
                f"You are a security auditor and code reviewer. Find every bug, "
                f"security vulnerability, edge case, and design flaw in this solution. "
                f"Be thorough and specific.\n\n"
                f"Task: {task}\n\nSolution:\n{current[:4000]}"
            )
            attack = await self._llm_client.invoke([
                {"role": "user", "content": attack_prompt},
            ])

            # Step 3: Fix based on attack
            trace.append({
                "type": "thought",
                "content": f"Round {round_num + 1}: Fixing issues...",
            })
            fix_prompt = (
                f"Here are the issues found in your solution:\n\n{attack[:3000]}\n\n"
                f"Rewrite the solution to address ALL of these issues. "
                f"Produce a complete, corrected solution.\n\n"
                f"Original task: {task}"
            )
            current = await self._llm_client.invoke([
                {"role": "user", "content": fix_prompt},
            ])

        # Step 4: Final verification
        trace.append({"type": "thought", "content": "Final verification pass..."})
        verify_prompt = (
            f"Perform a final review of this solution. If there are remaining issues, "
            f"note them as known limitations.\n\n"
            f"Solution:\n{current[:4000]}"
        )
        verification = await self._llm_client.invoke([
            {"role": "user", "content": verify_prompt},
        ])

        answer = (
            f"{current}\n\n---\n**Final Verification:**\n{verification}"
        )

        return ParadigmResult(
            answer=answer,
            reasoning_trace=trace,
            iterations=1 + self._rounds * 2 + 1,
        )


class SelfConsistencyParadigm(BaseParadigm):
    """Self-Consistency: sample N answers at high temperature → majority vote.

    Suitable for classification, decision, and QA tasks with clear answers.
    """

    def __init__(
        self,
        llm_client: LLMClient,
        action_registry: ActionRegistry,
        samples: int = 7,
        temperature: float = 0.7,
    ) -> None:
        super().__init__(llm_client, action_registry)
        self._samples = samples
        self._temperature = temperature

    async def run(self, task: str, context: str = "") -> ParadigmResult:
        trace: list[dict[str, Any]] = [
            {"type": "thought", "content": f"Self-Consistency: sampling {self._samples} answers..."}
        ]

        # Generate N samples in parallel
        async def _sample() -> str:
            return await self._llm_client.invoke([
                {"role": "user", "content": f"Task: {task}\n\nContext: {context}\n\nProvide your answer concisely."},
            ])

        samples = await asyncio.gather(*[_sample() for _ in range(self._samples)])

        # Use LLM as judge to determine the consensus answer
        judge_prompt = (
            f"Task: {task}\n\n"
            f"Below are {self._samples} independent answers to this task. "
            f"Identify the consensus — what do most answers agree on? "
            f"If there's disagreement, note it. Produce a single, best answer.\n\n"
            + "\n\n---\n\n".join(
                f"Answer {i+1}:\n{s[:500]}" for i, s in enumerate(samples)
            )
        )
        consensus = await self._llm_client.invoke([
            {"role": "user", "content": judge_prompt},
        ])

        trace.append({
            "type": "thought",
            "content": f"Synthesized consensus from {self._samples} samples.",
        })

        return ParadigmResult(
            answer=consensus,
            reasoning_trace=trace,
            iterations=self._samples + 1,
        )


__all__ = [
    "AdversarialVerificationParadigm",
    "SelfConsistencyParadigm",
    "TreeOfThoughtParadigm",
]
