"""Plan DAG Visualizer — render PlanDAG as Mermaid or JSON."""

from __future__ import annotations

import json

from coding_agents.core.plan.dag import PlanDAG, PlanStep, StepKind

_STEP_KIND_EMOJI: dict[StepKind, str] = {
    StepKind.RESEARCH: "🔍",
    StepKind.PLAN: "📋",
    StepKind.CODE: "✏️",
    StepKind.TEST: "🧪",
    StepKind.REVIEW: "👀",
    StepKind.OBSERVE: "📊",
    StepKind.ASK_USER: "❓",
    StepKind.GATE: "🚦",
}


def render_mermaid(dag: PlanDAG) -> str:
    """Render a PlanDAG as a Mermaid flowchart.

    Args:
        dag: The PlanDAG to render.

    Returns:
        A Mermaid flowchart string suitable for embedding in Markdown.
    """
    lines: list[str] = ["```mermaid", "flowchart TD"]

    # Render each step as a node
    for step in dag.steps:
        emoji = _STEP_KIND_EMOJI.get(step.kind, "")
        label = f"{emoji} {step.title}<br/><i>{step.kind.value}</i>"
        if step.parallel_group:
            label += f"<br/>[group: {step.parallel_group}]"

        shape = "(( ))" if step.kind == StepKind.GATE else "[ ]"
        if step.kind == StepKind.ASK_USER:
            shape = "{ }"

        safe_label = label.replace('"', "'")
        lines.append(f"    {step.id}{shape[0]}\"{safe_label}\"{shape[1]}")

    # Render edges
    for from_id, to_id, slot in dag.edges:
        lines.append(f"    {from_id} -->|{slot}| {to_id}")

    lines.append("```")
    return "\n".join(lines)


def render_json(dag: PlanDAG, indent: int = 2) -> str:
    """Render a PlanDAG as a JSON string.

    Args:
        dag: The PlanDAG to render.
        indent: JSON indentation level.

    Returns:
        A JSON string representation.
    """

    def _step_to_dict(step: PlanStep) -> dict:
        result: dict = {
            "id": step.id,
            "kind": step.kind.value,
            "title": step.title,
            "description": step.description,
        }
        if step.inputs:
            result["inputs"] = step.inputs
        if step.outputs:
            result["outputs"] = step.outputs
        if step.capabilities:
            result["capabilities"] = step.capabilities
        if step.cost_estimate_usd:
            result["cost_estimate_usd"] = step.cost_estimate_usd
        if step.parallel_group:
            result["parallel_group"] = step.parallel_group
        if step.user_approval_required:
            result["user_approval_required"] = True
        if step.max_retries != 2:
            result["max_retries"] = step.max_retries
        return result

    return json.dumps(
        {
            "goal": dag.goal,
            "budget_usd": dag.budget_usd,
            "estimated_runtime_s": dag.estimated_runtime_s,
            "risks": dag.risks,
            "fingerprint": dag.fingerprint,
            "steps": [_step_to_dict(s) for s in dag.steps],
            "edges": [{"from": f, "to": t, "slot": s} for f, t, s in dag.edges],
        },
        indent=indent,
    )


__all__ = ["render_json", "render_mermaid"]
